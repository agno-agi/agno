import time
from collections import deque
from functools import partial
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional

from agno.agent import Agent
from agno.os.interfaces.slack import executor
from agno.os.interfaces.slack.context import (
    EventContext,
    SlackContext,
    new_event_context,
    resolve_context,
    resolve_proactive_thread,
)
from agno.os.interfaces.slack.followups import REPLY_DECISION_MAX_CHARS, reply_not_needed
from agno.os.interfaces.slack.helpers import (
    DEFAULT_SUGGESTED_PROMPTS,
    extract_event_context,
    post_ephemeral,
    set_suggested_prompts,
    should_respond,
    slack_error_code,
    update_message,
)
from agno.os.interfaces.slack.message_links import links_message
from agno.os.interfaces.slack.ids import parse_view_choice_action_id, parse_view_picked_block_id, view_picked_block_id
from agno.os.interfaces.slack.security import (
    arecord_slack_decision,
    authorize_run,
    authorize_sender,
    authorize_unmapped,
    post_refusal,
)
from agno.team import Team
from agno.utils.log import log_debug, log_warning

_NOT_LINKED_MESSAGE = "Your Slack account is not linked to an account on this AgentOS."
_CHOICES_OFF_MESSAGE = "These choices are no longer active."
_NOT_VIEW_OWNER_MESSAGE = "Only the person who requested this view can answer here."

# How long a thread found without this bot stays unasked; the bot can post in it unseen, so it is short
_THREAD_CLOSED_SECONDS = 60.0

# Subtypes that indicate lifecycle events, not user messages
_IGNORED_SUBTYPES = frozenset(
    {
        "message_changed",
        "message_deleted",
        "message_replied",
        "channel_join",
        "channel_leave",
        "channel_topic",
        "channel_purpose",
        "channel_name",
        "channel_archive",
        "channel_unarchive",
        "channel_convert_to_private",
        "channel_convert_to_public",
        "channel_posting_permissions",
        "group_join",
        "group_leave",
        "group_topic",
        "group_purpose",
        "group_name",
        "group_archive",
        "group_unarchive",
        "pinned_item",
        "unpinned_item",
        "reminder_add",
        "bot_add",
        "bot_remove",
    }
)


def _is_bot_message(event: Dict[str, Any]) -> bool:
    return bool(event.get("bot_id") or event.get("subtype") == "bot_message")


def should_process(event: Dict[str, Any], ctx: SlackContext) -> bool:
    """Return True if event should be processed, False to skip."""
    raw = extract_event_context(event)
    subtype = event.get("subtype")

    if subtype in _IGNORED_SUBTYPES:
        log_debug(f"Slack event skipped: ignored subtype {subtype}")
        return False

    # Skip own messages (bot_id for bot posts, user for as_user posts)
    if ctx.bot_id and raw["bot_id"] == ctx.bot_id:
        log_debug("Slack event skipped: own message")
        return False
    if ctx.bot_user_id and raw["user"] == ctx.bot_user_id:
        log_debug("Slack event skipped: own message")
        return False

    # Skip bot messages unless opted in; without the bot's own ids its replies look like another app's
    if _is_bot_message(event) and (not ctx.respond_to_other_apps or not (ctx.bot_id or ctx.bot_user_id)):
        log_debug("Slack event skipped: another app's message")
        return False

    return True


async def _authorize_event(event_context: EventContext, client: Any, ctx: SlackContext) -> bool:
    """Run the message under the sender's authority, mapped, default or none; a refused user gets an ephemeral."""
    from agno.os.auth import _authorization_enforced

    # A refusal of a message in the channel is shown under it; in the thread it would start, the sender never sees it
    thread_ts = None if event_context.event.get("ts") == event_context.thread_ts else event_context.thread_ts
    # Under authorize_senders a sender users= does not list runs as their own user in the user directory
    if ctx.authorize_senders and (ctx.users is None or ctx.users.get(event_context.owner) is None):
        return await authorize_sender(ctx, event_context, client, thread_ts)
    # Without users=, the message runs and its permission checks use the default role, or no roles
    if ctx.users is None:
        return await authorize_unmapped(ctx, event_context, client, event_context.owner, thread_ts)
    principal = ctx.users.get(event_context.owner)
    # Under authorization, a member users= leaves out runs with the default role's access when one is set
    if principal is None and ctx.default_role is not None and _authorization_enforced(ctx.app):
        return await authorize_unmapped(ctx, event_context, client, event_context.owner, thread_ts)
    if principal is None:
        await post_refusal(ctx, event_context, client, event_context.owner, _NOT_LINKED_MESSAGE, thread_ts)
        await arecord_slack_decision(ctx, event_context.owner, allowed=False, reason="user_not_linked")
        return False
    if not await authorize_run(ctx, event_context, principal, client, event_context.owner, thread_ts):
        return False
    event_context.user_id = principal
    return True


def _is_channel_message(event: Dict[str, Any]) -> bool:
    return event.get("type") == "message" and event.get("channel_type") != "im"


def _is_thread_followup(event: Dict[str, Any], ctx: SlackContext) -> bool:
    if not ctx.reply_to_thread_after_mention or not ctx.reply_to_mentions_only or not ctx.bot_user_id:
        return False
    if not _is_channel_message(event):
        return False

    channel = event.get("channel")
    thread_ts = event.get("thread_ts")
    if not channel or not thread_ts or thread_ts == event.get("ts") or not event.get("user") or _is_bot_message(event):
        return False
    # The app_mention delivery handles a tagged reply.
    return f"<@{ctx.bot_user_id}>" not in (event.get("text") or "")


def _is_untagged_channel_message(event: Dict[str, Any], ctx: SlackContext) -> bool:
    """Whether a channel message that does not mention the bot may be skipped."""
    if not ctx.reply_to_relevant_only or not ctx.bot_user_id:
        return False
    if not _is_channel_message(event):
        return False
    # A message that mentions the bot is addressed to it.
    return f"<@{ctx.bot_user_id}>" not in (event.get("text") or "")


def _thread_key(channel: str, thread_ts: str) -> str:
    return f"thread_engaged:{channel}:{thread_ts}"


def _engages_bot(message: Dict[str, Any], ctx: SlackContext) -> bool:
    """Whether a thread message is this bot's own post or mentions it."""
    if message.get("user") == ctx.bot_user_id or (ctx.bot_id and message.get("bot_id") == ctx.bot_id):
        return True
    return f"<@{ctx.bot_user_id}>" in (message.get("text") or "")


async def _thread_engages_bot(event_context: EventContext, client: Any, ctx: SlackContext) -> bool:
    """Check engagement and collect the thread for the same run that decides whether to answer."""
    key = _thread_key(event_context.channel, event_context.thread_ts)
    cached = ctx.lookup_cache.get(key)
    # Only local Agent and Team runs can receive a turn-specific tool.
    selective = isinstance(ctx.entity, (Agent, Team))
    if cached is True and not selective:
        return True
    # Under reply_to_relevant_only the agent may have answered in the thread since, so it is read for each reply
    if cached is not True and cached is not None and time.monotonic() < cached and not ctx.reply_to_relevant_only:
        return False
    engaged = cached is True
    root = None
    recent: Deque[Dict[str, str]] = deque(maxlen=8)
    cursor: Optional[str] = None
    try:
        while True:
            kwargs: Dict[str, Any] = {"channel": event_context.channel, "ts": event_context.thread_ts, "limit": 200}
            if selective:
                kwargs.update(latest=event_context.message_ts, inclusive=False)
            if cursor:
                kwargs["cursor"] = cursor
            response = await client.conversations_replies(**kwargs)
            for message in response.get("messages") or []:
                if message.get("ts") == event_context.message_ts:
                    continue
                engaged = engaged or _engages_bot(message, ctx)
                if selective:
                    sender = message.get("user")
                    own_post = sender == ctx.bot_user_id or (ctx.bot_id and message.get("bot_id") == ctx.bot_id)
                    quoted = {
                        "speaker": "assistant" if own_post else sender or "participant",
                        "text": (message.get("text") or "")[:800],
                    }
                    if root is None:
                        root = quoted
                    else:
                        recent.append(quoted)
            cursor = (response.get("response_metadata") or {}).get("next_cursor")
            if not cursor or (engaged and not selective):
                break
        if engaged and selective:
            event_context.thread_context = ([root] if root else []) + list(recent)
    except Exception as exc:
        # A failed lookup is not cached, so the next reply asks again; warned once, not per reply
        if "thread_lookup" not in ctx.failing:
            log_warning(f"Slack thread lookup failed: {type(exc).__name__} ({slack_error_code(exc)})")
        ctx.failing.add("thread_lookup")
        if selective and engaged:
            # We know the bot joined. Keep the option to skip, without quoting an incomplete thread.
            event_context.thread_context = []
            return True
        return False
    ctx.failing.discard("thread_lookup")
    # A mention accepted during the lookup has already opened the thread
    if engaged or ctx.lookup_cache.get(key) is not True:
        ctx.lookup_cache.set(key, True if engaged else time.monotonic() + _THREAD_CLOSED_SECONDS)
    return engaged


def _is_plain_short_text(event_context: EventContext) -> bool:
    # The decision model is shown the text and the quoted thread only, so it judges a reply that is nothing more
    event, text = event_context.event, event_context.text
    return bool(
        event_context.thread_context
        and not event_context.proactive_thread
        and not event.get("files")
        and not event.get("attachments")
        and not links_message(text)
        and len(text) <= REPLY_DECISION_MAX_CHARS
    )


async def _skips_followup(event_context: EventContext, ctx: SlackContext) -> bool:
    """Ask the reply decision model about an untagged thread reply it can judge; False leaves it to the agent."""
    model = getattr(ctx.company, "decision_model", None)
    if model is None or not _is_plain_short_text(event_context):
        return False
    awaits_approval = any(
        parked.channel == event_context.channel and parked.thread_ts == event_context.thread_ts
        for parked in ctx.runs.parked()
    )
    return await reply_not_needed(
        model, event_context.text, event_context.thread_context or [], event_context.owner, awaits_approval
    )


async def handle_message(
    payload: Dict[str, Any],
    client: Any,
    ctx: SlackContext,
    *,
    choice: Optional[int] = None,
    on_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> None:
    event = payload.get("event") or {}
    if not should_process(event, ctx):
        return
    responds = should_respond(event, ctx.reply_to_mentions_only)
    if not responds and (
        not _is_thread_followup(event, ctx) or not ((event.get("text") or "").strip() or event.get("files"))
    ):
        return
    event_context = new_event_context(payload, ctx, choice)
    # A view's choice answers the bot, so only a typed channel message can be skipped
    if responds and choice is None and _is_untagged_channel_message(event, ctx):
        event_context.thread_context, event_context.channel_message = [], True
    if responds and (
        (ctx.reply_to_thread_after_mention and event.get("type") == "app_mention")
        or (ctx.reply_to_relevant_only and _engages_bot(event, ctx))
    ):
        # A mention opens its thread to untagged replies, over an earlier lookup that found none
        ctx.lookup_cache.set(_thread_key(event_context.channel, event_context.thread_ts), True)
    # The same message is already being answered (app_mention + message, or a redelivery),
    # or was stopped before its other delivery arrived
    if ctx.runs.find_run(event_context.run_id) is not None or ctx.runs.was_stopped(event_context.run_id):
        return
    # Register before the first await, so an early Stop finds the run
    ctx.runs.register(event_context)
    skipped = False
    try:
        if not responds and (not await _thread_engages_bot(event_context, client, ctx) or event_context.stopped):
            ctx.runs.unregister(event_context.run_id)
            return
        # The agent is shown the thread it takes part in, since a short reply can answer its question or report
        if event_context.channel_message and event_context.thread_ts != event_context.message_ts:
            await _thread_engages_bot(event_context, client, ctx)
        await resolve_context(event_context, payload, client, ctx)
        authorized = await _authorize_event(event_context, client, ctx)
        if authorized:
            await resolve_proactive_thread(event_context, ctx)
            # Asked only for a sender allowed to run the agent, and before a run or a queue ticket exists
            skipped = await _skips_followup(event_context, ctx)
    except BaseException:
        ctx.runs.unregister(event_context.run_id)
        raise
    if not authorized or skipped:
        ctx.runs.unregister(event_context.run_id)
        return
    await executor.run_event(event_context, client, ctx, on_start=on_start)


def _picked_choices(blocks: List[Dict[str, Any]]) -> List[int]:
    """The choices already picked on a view, in the order they were picked."""
    for block in blocks:
        picked = parse_view_picked_block_id(str(block.get("block_id") or ""))
        if picked is not None:
            return picked
    return []


def _mark_choices(blocks: List[Dict[str, Any]], picked: List[int]) -> List[Dict[str, Any]]:
    """List the picks under the buttons, in the order they were picked; every button stays and can be clicked."""
    new_blocks = []
    for block in blocks:
        if parse_view_picked_block_id(str(block.get("block_id") or "")) is not None:
            continue
        new_blocks.append(block)
        if block.get("type") != "actions":
            continue
        labels = {
            parse_view_choice_action_id(str(button.get("action_id") or "")): str(
                (button.get("text") or {}).get("text") or ""
            )
            for button in block.get("elements") or []
        }
        shown = [choice for choice in picked if choice in labels]
        if shown:
            new_blocks.append(
                {
                    "type": "context",
                    "block_id": view_picked_block_id(shown),
                    "elements": [{"type": "mrkdwn", "text": f"Picked: {', '.join(labels[c] for c in shown)}"}],
                }
            )
    return new_blocks


async def _mark_choice(
    client: Any, ctx: SlackContext, channel: str, message: Dict[str, Any], text: str, choice: int
) -> None:
    """Mark a started choice on its view, keeping the marks of choices that started since this click."""
    ts, thread = message["ts"], message["thread_ts"]
    # Two quick choices each read the view under its lock, so the later update keeps the earlier mark
    async with ctx.runs.view_lock(channel, ts):
        blocks = message.get("blocks") or []
        picked = _picked_choices(blocks) + [choice]
        try:
            response = await client.conversations_replies(
                channel=channel, ts=thread, oldest=ts, latest=ts, inclusive=True
            )
            current = next((m for m in response.get("messages") or [] if m.get("ts") == ts), None)
        except Exception:
            # A failed read marks the view from this click's blocks
            current = None
        if current is not None and current.get("blocks"):
            blocks = current["blocks"]
            # Picks already on the view came first, so the line lists the choices in the order they were made
            picked = _picked_choices(blocks) + picked
        await update_message(client, channel, ts, text, _mark_choices(blocks, list(dict.fromkeys(picked))))


async def handle_view_choice(payload: Dict[str, Any], client: Any, ctx: SlackContext) -> None:
    """Treat a confirmed, visible answer as a new turn from its sender, never as a pause decision."""
    message = payload.get("message") or {}
    actions = payload.get("actions") or []
    user = (payload.get("user") or {}).get("id")
    channel = (payload.get("channel") or {}).get("id")
    thread = message.get("thread_ts")
    if not ctx.generated_views or not ctx.markdown:
        # Choices posted before views were turned off start no turn
        if user and channel:
            await post_ephemeral(client, channel, user, _CHOICES_OFF_MESSAGE, thread)
        return
    if not ctx.bot_user_id or message.get("user") != ctx.bot_user_id or len(actions) != 1:
        return
    action = actions[0]
    # The turn is the view's own message, so a Task's result delivery finds who chose
    ts = message.get("ts")
    if not (user and channel and thread and ts):
        return
    if user != action.get("value"):
        await post_ephemeral(client, channel, user, _NOT_VIEW_OWNER_MESSAGE, thread)
        return
    # Never take a hidden prompt, channel or thread from a button value.
    text = (action.get("text") or {}).get("text")
    if not text or not any(
        button.get("action_id") == action.get("action_id")
        and button.get("value") == user
        and (button.get("text") or {}).get("text") == text
        and button.get("confirm")
        for block in message.get("blocks") or []
        if block.get("type") == "actions"
        for button in block.get("elements") or []
    ):
        return
    choice = parse_view_choice_action_id(action["action_id"])
    if choice is None:
        return
    event = {
        "type": "app_mention" if ctx.reply_to_mentions_only else "message",
        "channel": channel,
        "thread_ts": thread,
        "ts": ts,
        "user": user,
        "text": f"I chose {text}",
    }
    if channel.startswith("D"):
        event["channel_type"] = "im"
    # The turn's run id is the view's and the button's: a second click on the same button finds that run, live or
    # stored, and starts none, while another button is a new turn. Every button stays, and a started choice is marked
    # on the view; a refused or busy turn leaves the view as it was.
    await handle_message(
        {"event": event, "team_id": (payload.get("team") or {}).get("id")},
        client,
        ctx,
        choice=choice,
        on_start=partial(_mark_choice, client, ctx, channel, message, message.get("text") or text, choice),
    )


async def handle_dismiss(payload: Dict[str, Any], client: Any, ctx: SlackContext) -> None:
    """Remove the ephemeral whose Dismiss was pressed; only its reader sees and can press it."""
    from slack_sdk.webhook.async_client import AsyncWebhookClient

    # A delete through a click on a channel message would remove it for everyone
    if not (payload.get("container") or {}).get("is_ephemeral"):
        return
    # An ephemeral cannot be deleted by id, only through the response_url of a click on it
    response_url = payload.get("response_url")
    if not response_url:
        return
    try:
        response = await AsyncWebhookClient(response_url, ssl=ctx.ssl).send_dict({"delete_original": True})
    except Exception as exc:
        log_warning(f"Slack dismiss failed: {type(exc).__name__}: {exc}")
        return
    # Slack answers a refused delete with a status, not an exception
    if response.status_code != 200:
        log_warning(f"Slack dismiss failed: {response.status_code} {response.body}")


async def handle_app_home_opened(payload: Dict[str, Any], client: Any, ctx: SlackContext) -> None:
    event = payload.get("event") or {}
    # The agent view's Messages tab; a thread gets its prompts from assistant_thread_started
    if event.get("tab") != "messages" or event.get("thread_ts") or not event.get("channel"):
        return
    try:
        await client.assistant_threads_setSuggestedPrompts(
            channel_id=event["channel"], prompts=ctx.suggested_prompts or DEFAULT_SUGGESTED_PROMPTS
        )
    except Exception as e:
        # An assistant-view app gets not_agent_app here; warned once, not per open
        if "messages_tab_prompts" not in ctx.failing:
            log_warning(f"Failed to set Messages-tab suggested prompts: {str(e)}")
        ctx.failing.add("messages_tab_prompts")
        return
    ctx.failing.discard("messages_tab_prompts")


async def handle_assistant_thread_started(payload: Dict[str, Any], client: Any, ctx: SlackContext) -> None:
    thread = (payload.get("event") or {}).get("assistant_thread") or {}
    channel = thread.get("channel_id", "")
    thread_ts = thread.get("thread_ts", "")
    if not (channel and thread_ts):
        return
    # The first message of this thread is a reply under Slack's root, so mark the thread for its title
    ctx.runs.mark_thread_started(channel, thread_ts)
    await set_suggested_prompts(client, channel, thread_ts, ctx.suggested_prompts)


async def handle_session_stopped(payload: Dict[str, Any], client: Any, ctx: SlackContext) -> None:
    event = payload.get("event") or {}
    streaming_message_ts = event.get("streaming_message_ts") or []
    if isinstance(streaming_message_ts, str):
        streaming_message_ts = [streaming_message_ts]
    await executor.stop_runs(
        ctx,
        client,
        event.get("user", ""),
        event.get("channel", ""),
        event.get("thread_ts", ""),
        streaming_message_ts,
    )
