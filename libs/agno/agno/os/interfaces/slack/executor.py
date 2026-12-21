from __future__ import annotations

import asyncio
import contextlib
import html
import inspect
import math
import time
from functools import partial
from types import SimpleNamespace
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    Dict,
    List,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
    Union,
)

from fastapi import HTTPException
from slack_sdk.errors import SlackApiError

from agno.agent import Agent, RemoteAgent, RunEvent
from agno.agents._hitl import (
    awaiting_decision,
    db_call,
    hitl_state,
    live_native_run,
    pending_ids,
    read_run,
    tail_stored,
)
from agno.agents.base import BaseExternalAgent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.exceptions import InputCheckError, SessionBusyError
from agno.os.interfaces.slack.durable import (
    accept_turn,
    cancel_paused_ticket,
    cancel_reaches,
    continue_payload,
    live_reply_mark,
    turn_payload,
    waits_behind_stop,
)
from agno.os.interfaces.slack.events import STOPPED_TEXT, WORKFLOW_PAUSED_TEXT, _normalize_event, process_event
from agno.os.interfaces.slack.followups import followup_context, skipped_reply
from agno.os.interfaces.slack.helpers import (
    REJECTED_LAYOUT_CODES,
    add_tool_sources,
    answer_sources,
    attach_sources,
    build_run_metadata,
    clear_status,
    delete_awaiting_indicator,
    download_event_files_async,
    fold_headings,
    post_ephemeral,
    run_error_reply,
    send_slack_message_async,
    set_title,
    slack_delivery_kwargs,
    slack_error_code,
    sources_plans,
    start_status,
    strip_bot_mention,
    update_message,
    upload_response_media_async,
)
from agno.os.interfaces.slack.message_links import with_linked_messages
from agno.os.interfaces.slack.pause import finalize_pause, pause_labels, post_pause_card
from agno.os.interfaces.slack.security import arecord_click, can_act
from agno.os.interfaces.slack.state import StreamState
from agno.os.interfaces.slack.stream import FENCE_CLOSE, FENCE_OPEN, SlackStream, StreamStopped, fence_open
from agno.os.interfaces.slack.types import tool_args, tool_name, truncate
from agno.os.interfaces.slack.views import VIEW_FENCE, VIEW_FORMAT, SlackView, is_view_prefix, parse_view, post_view
from agno.os.job_queue import (
    WORKER_LOST_REPLY,
    acontinue_via_queue,
    araise_if_ticket_owns_continue,
    get_active_queue_worker,
)
from agno.os.manager.linked_work import _checked_slack_results, _SlackReceipts
from agno.os.manager.proactive import PROACTIVE_THREAD_DEPENDENCY
from agno.os.services.runs import cancel_component_run
from agno.os.utils import (
    acomplete_continue_stream,
    adeliver_native_decisions,
    await_stored_run,
    queued_run_tail_streamer,
    run_ticket_active,
)
from agno.run.authorization import authorization_scope
from agno.run.background import (
    TERMINAL_RUN_EVENT_TYPES,
    map_background_stream_to_run_events,
    terminal_run_event_from_run_output,
)
from agno.run.base import RunErrorCause, RunStatus
from agno.team import RemoteTeam, Team
from agno.utils.log import log_error, log_warning
from agno.utils.response import get_paused_content
from agno.workflow import RemoteWorkflow, Workflow

if TYPE_CHECKING:
    from agno.os.interfaces.slack.context import EventContext, SlackContext
    from agno.os.interfaces.slack.helpers import Source
    from agno.run.requirement import RunRequirement

_ERROR_MESSAGE = "Sorry, there was an error processing your message."
_BUSY_MESSAGE = "Still working on an earlier message in this thread. Send yours again when I reply."
_UNSUPPORTED_FILES_MESSAGE = "This agent can't read that kind of file, such as audio or video; send the text instead."
_SANDBOX_FILES_MESSAGE = "This agent can't take these files ({error}); send fewer or smaller files or the text instead."
_AWAITING_DECISION_MESSAGE = "Waiting for a decision on the approval above. Approve or deny it, then send yours again."
_CANNOT_STOP_MESSAGE = "This agent cannot be stopped."
_NOT_OWNER_STOP_MESSAGE = "Only <@{owner}> can stop this."
_STOP_ELSEWHERE_MESSAGE = (
    "This cannot be stopped from here: another server is running it. Its reply will still be posted."
)
_STOPPED_NOTE = "Stopped by user"
# Slack refuses a longer markdown block
_MARKDOWN_BLOCK_LIMIT = 12_000
_WAITS_FOR_STOP_MESSAGE = "The stopped reply ends at its next step. Yours runs after it."
APPROVAL_NOT_RECORDED_MESSAGE = "Could not record the decision. Please try again."
NO_LONGER_ACTIVE_MESSAGE = "This approval is no longer active."

# Before a native continuation's own RunContinued, a replay of its first leg shows only these events
_FIRST_LEG_EVENTS = frozenset(
    {RunEvent.run_content.value, RunEvent.run_intermediate_content.value, RunEvent.run_paused.value}
)

_REMOTE_TYPES = (RemoteAgent, RemoteTeam, RemoteWorkflow)

# How long a queued run whose ticket is no longer live may take to show how it ended
_TICKET_SETTLED_SECONDS = 10.0

# Stands for the stored run of a ticket a worker has not settled yet
_UNSETTLED_RUN = SimpleNamespace(status=RunStatus.running)

# The causes of a run AgentOS failed because the server running it stopped
_SERVER_STOPPED = frozenset({RunErrorCause.worker_lost.value, RunErrorCause.worker_shutdown.value})

# A stored run in one of these states answered its message, or is answering it elsewhere
_HANDLED_STATUSES = frozenset({RunStatus.completed.value, RunStatus.cancelled.value, RunStatus.running.value})


class DecisionRefused(Exception):
    """A decision was not accepted, so nothing ran and the card stays live; its message, if any, asks to retry."""

    pass


def _slack_dependencies(event_context: "EventContext", ctx: "SlackContext") -> Dict[str, Any]:
    dependencies: Dict[str, Any] = {
        "Slack channel": f"#{event_context.channel_name}" if event_context.channel_name else event_context.channel,
        "Slack channel_id": event_context.channel,
        "Slack thread_ts": event_context.thread_ts,
    }
    # The sender's id lets the agent mention them (<@id>); the name is their own profile text, not proof of identity
    if event_context.display_name:
        dependencies["Slack user"] = event_context.display_name
    # Only a human sender can be mentioned; a bot sender's id is left out
    if event_context.event.get("user"):
        dependencies["Slack user_id"] = event_context.owner
    if event_context.thread_context:
        dependencies["Slack thread context (quoted messages)"] = event_context.thread_context
    # A reply under a proactive post is given the post, its requested action and what its item is now.
    if event_context.proactive_thread:
        dependencies[PROACTIVE_THREAD_DEPENDENCY] = event_context.proactive_thread
    if ctx.generated_views and ctx.markdown:
        dependencies["Slack reply format"] = VIEW_FORMAT
    return dependencies


def _run_kwargs(event_context: "EventContext", ctx: "SlackContext", media: tuple) -> Dict[str, Any]:
    files, images, videos, audio = media
    sandboxed = isinstance(ctx.entity, BaseExternalAgent) and ctx.entity.sandbox is not None
    kwargs: Dict[str, Any] = {
        "user_id": event_context.user_id,
        "session_id": event_context.session_id,
        "metadata": build_run_metadata(
            event_context.display_name,
            event_context.user_id,
            {
                "channel_id": event_context.channel,
                "thread_id": event_context.thread_ts,
                "user": event_context.owner,
                "message_text": event_context.text,
                # A sandbox request carries run metadata, which agent code inside the sandbox could read
                "action_token": None if sandboxed else event_context.action_token,
                "message_ts": event_context.message_ts,
                "choice": event_context.choice,
                # The workspace the message came from, for tools that act on "this channel"
                "team_id": event_context.team_id,
            },
        ),
        "dependencies": _slack_dependencies(event_context, ctx),
        "add_dependencies_to_context": True,
        "files": files or None,
        "images": images or None,
        "videos": videos or None,
        "audio": audio or None,
    }
    # Only turns that started with Slack result delivery can publish a background result.
    if getattr(ctx.company, "report_background_runs", False) and kwargs["metadata"]:
        kwargs["metadata"]["slack_thread_ts"] = event_context.thread_ts
        kwargs["metadata"]["slack_channel_id"] = event_context.channel
    # A remote run gets its id from the remote AgentOS; the event context is re-keyed from its first event
    if not isinstance(ctx.entity, _REMOTE_TYPES):
        kwargs["run_id"] = event_context.run_id
    return kwargs


def _start_run(event_context: "EventContext", ctx: "SlackContext", message_text: str, kwargs: Dict[str, Any]) -> Any:
    """Start the entity's run: a background run for native approvals, a queue ticket when durable, else an ordinary one.

    A stored run (the first two) is returned as its events; an ordinary one as the entity returns it.
    """
    entity = ctx.entity
    if getattr(entity, "_uses_native_hitl", False):
        # A native permission request outlives a Slack request, so the run is stored and resumable
        kwargs.update(stream=True, stream_events=True, background=True, run_id=event_context.run_id)
        events = entity.arun(message_text, **kwargs)
        return _follow_stored(
            map_background_stream_to_run_events(
                events, entity, run_id=event_context.run_id, session_id=event_context.session_id
            ),
            ctx,
            event_context,
        )
    payload = turn_payload(ctx, event_context, message_text, kwargs)
    if payload is not None:
        return _follow_stored(_queued_events(ctx, event_context, payload), ctx, event_context)
    if event_context.thread_context is not None:
        kwargs["run_context"] = followup_context(event_context.run_id, event_context.session_id, event_context.user_id)
    return entity.arun(message_text, **kwargs)


async def _queued_events(
    ctx: "SlackContext",
    event_context: "EventContext",
    payload: Optional[Dict[str, Any]] = None,
    tail_from: Optional[int] = None,
) -> AsyncIterator[Any]:
    """The events of a run on the durable queue, read from the queue's stream; a payload is accepted as its ticket."""
    event_context.queued = True
    if payload is not None:
        try:
            await accept_turn(ctx, event_context, payload)
        except Exception:
            event_context.queued = False
            raise
        # A stopped turn holds the session until its next step, so a turn behind it says why it waits
        if event_context.thread_context is None and await waits_behind_stop(event_context.run_id):
            await post_ephemeral(
                ctx.web(), event_context.channel, event_context.owner, _WAITS_FOR_STOP_MESSAGE, event_context.thread_ts
            )
    events = map_background_stream_to_run_events(
        queued_run_tail_streamer(event_context.run_id, from_index=tail_from),
        ctx.entity,
        run_id=event_context.run_id,
        session_id=event_context.session_id,
    )
    async for event in events:
        yield event


def _is_terminal(event: Any, run_id: str) -> bool:
    return getattr(event, "run_id", None) == run_id and isinstance(event, TERMINAL_RUN_EVENT_TYPES)


async def _stored_outcome(ctx: "SlackContext", event_context: "EventContext") -> Any:
    """The event for how a stored run ended, read from its stored run once it completes, pauses or fails."""
    entity = ctx.entity
    if getattr(entity, "_uses_native_hitl", False):
        run = await await_stored_run(
            partial(read_run, entity, event_context.run_id, event_context.session_id, event_context.user_id),
            event_context.run_id,
            entity.hitl_timeout,
            getattr(entity.sandbox, "execution_timeout", None),
        )
    else:

        async def settled_run() -> Any:
            # While a worker holds or awaits the ticket, the stored run may be the pause of the leg before
            if await run_ticket_active(event_context.run_id):
                return _UNSETTLED_RUN
            return await entity.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)

        # A queued run is waited on for as long as its ticket is queued or running
        run = await await_stored_run(settled_run, event_context.run_id, _TICKET_SETTLED_SECONDS, math.inf)
    if run is None:
        raise ValueError("Stored run is no longer available")
    return terminal_run_event_from_run_output(run)


async def _follow_stored(events: Any, ctx: "SlackContext", event_context: "EventContext") -> AsyncIterator[Any]:
    """A stored run's events; a stream cut short by stream_expired or error ends with its stored outcome."""
    finished = False
    async for event in events:
        finished = finished or _is_terminal(event, event_context.run_id)
        yield event
    if not finished:
        yield await _stored_outcome(ctx, event_context)


async def _already_handled(ctx: "SlackContext", run_id: str) -> bool:
    """Whether this message's run already ran, so a redelivery or a stopped message is not run again."""
    entity = ctx.entity
    db = getattr(entity, "db", None)
    if not isinstance(entity, (Agent, Team, Workflow, BaseExternalAgent)) or not isinstance(db, (BaseDb, AsyncBaseDb)):
        return False
    try:
        saved = await db_call(db, "get_run", run_id, deserialize=False)
    except Exception:
        # A failed read is "not saved": answering twice beats dropping the message
        return False
    if saved is None:
        return False
    status = saved.get("status") if isinstance(saved, dict) else getattr(saved, "status", None)
    return str(getattr(status, "value", status)) in _HANDLED_STATUSES


async def _reply(
    client: Any,
    ctx: "SlackContext",
    event_context: "EventContext",
    message: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    return await send_slack_message_async(
        client,
        channel=event_context.channel,
        thread_ts=event_context.thread_ts,
        message=message,
        unfurl_links=ctx.unfurl_links,
        unfurl_media=ctx.unfurl_media,
        mrkdwn=ctx.markdown,
        metadata=metadata,
    )


def _split_view(
    response: Any, content: str, listed: Dict[str, "Source"]
) -> Tuple[str, Union[SlackView, str, None], str]:
    """The text before the reply's view, the view and the text after it, when the model's last answer is one."""
    view, after = parse_view(content, listed)
    if view is not None:
        return "", view, after
    if VIEW_FENCE not in content:
        return content, None, ""
    # Text before a tool call is a message of its own; the answer after the tools can still be a whole view.
    answer = next(
        (m.get_content_string() for m in reversed(getattr(response, "messages", None) or []) if m.role == "assistant"),
        "",
    ).strip()
    body = content.rstrip()
    view, after = parse_view(answer, listed) if answer and body.endswith(answer) else (None, "")
    return (body[: -len(answer)], view, after) if view is not None else (content, None, "")


async def _blocking_run(ctx: "SlackContext", event_context: "EventContext", error: SessionBusyError) -> Any:
    """The stored run that keeps the session busy, or None when it cannot be read."""
    if not error.run_id or not hasattr(ctx.entity, "aget_run_output"):
        return None
    try:
        return await ctx.entity.aget_run_output(run_id=error.run_id, session_id=event_context.session_id)
    except Exception:
        return None


async def _busy_message(ctx: "SlackContext", event_context: "EventContext", error: SessionBusyError) -> str:
    """Return the reply for a busy session; a run paused on an approval card says so."""
    if getattr(await _blocking_run(ctx, event_context, error), "status", None) == RunStatus.paused:
        return _AWAITING_DECISION_MESSAGE
    return _BUSY_MESSAGE


async def _cancel_expired_pause(ctx: "SlackContext", event_context: "EventContext", error: SessionBusyError) -> bool:
    """Cancel the busy session's native run when every request it waits on expired, e.g. across a restart."""
    if not getattr(ctx.entity, "_uses_native_hitl", False):
        return False
    return await cancel_expired_pause(ctx, await _blocking_run(ctx, event_context, error))


async def cancel_expired_pause(ctx: "SlackContext", run: Any) -> bool:
    """Cancel a native run paused on requests that all expired; True when it was cancelled."""
    if not getattr(ctx.entity, "_uses_native_hitl", False) or not awaiting_decision(run):
        return False
    requests = hitl_state(run).get("requests") or {}
    # An expired request can no longer be answered, so its run would keep the session busy forever
    if not all(
        (requests.get(tool_call_id) or {}).get("expires_at", 0) <= time.time() for tool_call_id in pending_ids(run)
    ):
        return False
    await _cancel_run(ctx, run.run_id)
    return True


async def _cancel_run(ctx: "SlackContext", run_id: str) -> None:
    try:
        await cancel_component_run(ctx.entity, run_id)
    except Exception as e:
        log_error(f"Failed to cancel run {run_id}: {str(e)}")


async def _rekey_remote(ctx: "SlackContext", event_context: "EventContext", run_id: str) -> None:
    stopped_before = event_context.stopped and event_context.run_id != run_id
    ctx.runs.rekey(event_context.run_id, run_id)
    # A Stop that came before the remote run named its id cancelled nothing there
    if stopped_before:
        await _cancel_run(ctx, run_id)


async def _render(
    events: Any,
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    state: StreamState,
    stream: SlackStream,
    *,
    set_thread_title: bool,
    on_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> None:
    """Render a run's events into the stream until its terminal event, then drain the rest unrendered."""
    first = True
    deciding = event_context.thread_context is not None
    async for chunk in events:
        if first:
            first = False
            # The run started, not refused as busy
            if on_start is not None:
                await on_start()
            state.lossy_events = event_context.queued
            chunk_run_id = getattr(chunk, "run_id", None)
            if isinstance(ctx.entity, _REMOTE_TYPES) and isinstance(chunk_run_id, str):
                await _rekey_remote(ctx, event_context, chunk_run_id)
        ev = getattr(chunk, "event", None)
        if event_context.stopped:
            # Nothing renders after a Stop, but a pause that beat the cancel must still be resolved
            if _normalize_event(str(ev or "")) == RunEvent.run_paused.value:
                state.paused_event = chunk
                state.terminal_status = "paused"
            continue
        kind = _normalize_event(str(ev or ""))
        if (
            kind == RunEvent.run_completed.value
            and getattr(chunk, "run_id", None) == event_context.run_id
            and str(getattr(chunk, "content", None) or "").strip()
        ):
            state.checked_results = _checked_slack_results(chunk, event_context.thread_ts)
        if event_context.thread_context is not None:
            tool = getattr(chunk, "tool", None)
            if tool is not None and tool.tool_name == "skip_reply":
                # Even a tool's start event would create a visible Slack card.
                if deciding and kind == RunEvent.tool_call_completed.value and not tool.tool_call_error:
                    state.skipped = True
                continue
            if deciding:
                if kind in (
                    RunEvent.reasoning_started.value,
                    RunEvent.reasoning_completed.value,
                    RunEvent.memory_update_started.value,
                    RunEvent.memory_update_completed.value,
                ):
                    continue
                if kind == RunEvent.tool_call_started.value:
                    await start_status(
                        client, event_context.channel, event_context.thread_ts, ctx.loading_text, ctx.loading_messages
                    )
                    deciding = False
        state.collect_media(chunk)
        if kind == RunEvent.run_started.value and getattr(chunk, "run_id", None) == event_context.run_id:
            # A run that failed and is tried again starts once more, and the failed attempt's pages are not its sources
            state.sources.clear()
        # A streamed RunContent carries only its own delta's citations, so the reply's sources add up
        # A member or step that does not stream its tool calls leaves them to the completion
        await answer_sources(ctx, chunk, state.sources)
        if kind == RunEvent.tool_call_completed.value and getattr(chunk, "tool", None):
            await add_tool_sources(ctx, [chunk.tool], state.sources)
        try:
            buffered = len(state.text_buffer)
            answered = stream.opened or state.sent_text or state.has_content()
            terminal = await process_event(ev, chunk, state, stream) if ev else False
            if state.terminal_status == "error" and not answered:
                # A run that failed before it showed anything has no answer to give sources for
                state.sources.clear()
            # Pauses and failures keep their own notice, never an unfinished view or its buttons.
            if state.terminal_status and not state.sent_text and ctx.generated_views and ctx.markdown:
                if is_view_prefix(state.text_buffer[:buffered]):
                    state.text_buffer = state.text_buffer[buffered:]
            # The first model response can include text before skip_reply. Keep it buffered until
            # a regular tool starts or _finish knows the turn ended without a skip.
            if state.has_content() and not deciding:
                # Titles exist only in direct messages
                if set_thread_title and event_context.event.get("channel_type") == "im":
                    set_thread_title = False
                    # Only the first message of a thread names it, so a title the user changed is kept
                    if event_context.message_ts == event_context.thread_ts or ctx.runs.take_thread_started(
                        event_context.channel, event_context.thread_ts
                    ):
                        # The title is the message without the bot's mention, not with the bot's name in its place
                        title = html.unescape(strip_bot_mention(event_context.event.get("text", ""), ctx.bot_user_id))
                        await set_title(client, event_context.channel, event_context.thread_ts, title)
                # A view is a single final Block Kit message. Hold its prefix even across token boundaries.
                if state.sent_text or not (ctx.generated_views and ctx.markdown and is_view_prefix(state.text_buffer)):
                    state.sent_text = True
                    # An error or Stopped line is not the answer
                    if not state.terminal_status:
                        event_context.sources, event_context.paused_message = state.sources, None
                    await stream.append(markdown_text=state.flush())
            # Text before a tool call is already shown; the text after it can still be a whole view.
            if kind == RunEvent.tool_call_started.value:
                state.sent_text = False
        except StreamStopped:
            # The user stopped the reply in Slack, possibly on another worker: stop the run, post nothing
            event_context.stopped = True
            await _cancel_run(ctx, event_context.run_id)
            continue
        if terminal:
            ctx.runs.mark_finished(event_context.run_id)
            # Drain without rendering so the run's cleanup after its terminal event still runs
            async for _ in events:
                pass
            return

    if deciding and event_context.queued and not state.skipped and not state.terminal_status:
        # A different replica may have seen the tool events. RunCompleted alone carries no tool calls.
        run = await ctx.entity.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        if run is not None:
            state.skipped = skipped_reply(run)


async def _record_checked_results(event: "EventContext", ctx: "SlackContext", results: List[str]) -> None:
    # Only a successfully delivered answer can replace the background notification.
    if not results or not getattr(ctx.company, "report_background_runs", False):
        return
    try:
        receipts = _SlackReceipts(ctx.entity.db, event.session_id, event.thread_ts)
        for run_id in results:
            await receipts.arecord(run_id)
    except Exception as exc:
        log_warning(f"Could not record background results already sent to Slack: {exc}")


async def _post_answer(
    client: Any,
    ctx: "SlackContext",
    event_context: "EventContext",
    content: str,
    metadata: Optional[Dict[str, Any]],
    sources: Dict[str, "Source"],
) -> Optional[Dict[str, Any]]:
    """Post an answer, as blocks when it has sources: beside text Slack would show only them. Returns its last message."""
    if not sources or not ctx.markdown:
        return await _reply(client, ctx, event_context, content, metadata)
    message = None
    while content.strip():
        cut = len(content)
        if cut > _MARKDOWN_BLOCK_LIMIT:
            limit = _MARKDOWN_BLOCK_LIMIT - len(FENCE_CLOSE)
            # Past the fence that reopens a code block, so each part takes some of the answer
            cut = content.rfind("\n", len(FENCE_OPEN), limit) + 1 or limit
        answer = content
        part, content = content[:cut], content[cut:]
        if content.strip() and fence_open(part):
            part, content = part.rstrip("\n") + FENCE_CLOSE, FENCE_OPEN + content
        # The reply's last message carries the mark
        mark = None if content.strip() else metadata
        try:
            response = await client.chat_postMessage(
                channel=event_context.channel,
                thread_ts=event_context.thread_ts,
                text=part,
                blocks=[{"type": "markdown", "text": part}],
                **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, ctx.markdown),
                **({"metadata": mark} if mark else {}),
            )
            message = response.get("message")
        except SlackApiError as exc:
            if slack_error_code(exc) not in REJECTED_LAYOUT_CODES:
                raise
            # Slack makes a block of every heading and takes 50, so what it refuses is cut again with them in bold
            bold = fold_headings(answer)
            if bold != answer:
                content = bold
                continue
            message = await _reply(client, ctx, event_context, part, mark)
    return message


async def _post_view(
    client: Any,
    ctx: "SlackContext",
    event_context: "EventContext",
    view: Any,
    after: str,
    metadata: Optional[Dict[str, Any]],
    sources: Dict[str, "Source"],
) -> None:
    """Post a generated view, the text after it, and the answer's sources under the last of them."""
    # The reply's last message carries the mark, as when text follows the view
    message = await post_view(client, event_context, view, None if after else metadata)
    if after:
        message = await _post_answer(client, ctx, event_context, after, metadata, sources)
    await attach_sources(client, event_context.channel, event_context.thread_ts, sources, message)


async def _attach_stopped(event_context: "EventContext", client: Any, stream: Optional[SlackStream] = None) -> None:
    """Add the sources of the text shown before a Stop or an error, under a pause's message when none came after it."""
    # The Stop and the end of its run both come here, so the first one takes them
    sources, event_context.sources = event_context.sources, {}
    message = event_context.paused_message or (stream.message if stream else None)
    await attach_sources(client, event_context.channel, event_context.thread_ts, sources, message)


async def _stop_early(
    event_context: "EventContext",
    stream: SlackStream,
    markdown_text: Optional[str] = None,
    chunks: Optional[Sequence[Mapping[str, Any]]] = None,
) -> None:
    """Stop a reply a Stop or an error ends early, with the sources of its text as at a normal end."""
    sources: Dict[str, "Source"] = {}
    # A pause's earlier message holds the text they rest on, and a closed stream takes no blocks
    if not event_context.paused_message and not stream.closed:
        # This stop lists them, so a Stop pressed while it waits for Slack adds none
        sources, event_context.sources = event_context.sources, {}
    try:
        await stream.stop(
            markdown_text=markdown_text,
            chunks=chunks,
            blocks=sources_plans(sources) or None,
        )
    finally:
        if sources and (stream.dropped_blocks or not stream.ended):
            # Slack ended it first, or the stop kept the answer without its blocks: _attach_stopped adds them
            event_context.sources = sources


async def _finish(
    event_context: "EventContext", client: Any, ctx: "SlackContext", state: StreamState, stream: SlackStream
) -> bool:
    """End a streamed reply by how the run ended; returns True when the run paused on a card."""
    paused = state.paused_event
    requirements = list(getattr(paused, "active_requirements", None) or [])
    if event_context.stopped:
        # A Stop handled here already ended the stream and the status
        handled = stream.closed
        # Slack takes no appends after a Stop and renders its own notice; open cards close as complete, not failed
        await _stop_early(
            event_context,
            stream,
            markdown_text=event_context.stop_notice,
            chunks=state.resolve_all_pending("complete", suffix="stopped") or None,
        )
        if state.terminal_status == "paused" and requirements:
            # The run paused before the cancel reached it; resolve the pause so it does not wait without a card
            ctx.runs.park_paused(event_context)
            await cancel_paused(event_context, client, ctx)
        elif not handled and not stream.ended:
            await clear_status(client, event_context.channel, event_context.thread_ts)
        await _attach_stopped(event_context, client, stream)
        return False

    # The reply's last message says which attempt of a queued turn it answers, for the sweep that posts missed ones
    mark = await live_reply_mark(event_context)
    if state.skipped and not state.terminal_status:
        ctx.runs.record_reply(mark)
        return False
    if state.terminal_status == "paused" and getattr(paused, "run_id", None) and requirements:
        written = event_context.sources is state.sources or state.has_content()
        awaiting_ts = await finalize_pause(
            client=client,
            stream=stream,
            state=state,
            run_id=event_context.run_id,
            channel=event_context.channel,
            thread_ts=event_context.thread_ts,
            requirements=requirements,
            unfurl_links=ctx.unfurl_links,
            unfurl_media=ctx.unfurl_media,
            mrkdwn=ctx.markdown,
        )
        event_context.sources = state.sources
        if written:
            event_context.paused_message = stream.message
        card_ts = await post_pause_card(
            client,
            paused,
            event_context.channel,
            event_context.thread_ts,
            awaiting_ts,
            owner=event_context.owner,
            unfurl_links=ctx.unfurl_links,
            unfurl_media=ctx.unfurl_media,
            mrkdwn=ctx.markdown,
            metadata=mark,
        )
        if not stream.ended:
            await clear_status(client, event_context.channel, event_context.thread_ts)
        ctx.runs.park_paused(event_context, card_ts=card_ts, awaiting_ts=awaiting_ts)
        if card_ts:
            ctx.runs.record_reply(mark)
        return True

    draft = state.take_intermediate()
    if draft:
        state.append_content(draft)
    remaining = state.flush()
    view, after = (
        parse_view(remaining, state.sources)
        if ctx.generated_views and ctx.markdown and not state.sent_text and not state.terminal_status
        else (None, "")
    )
    # A view is a message of its own, and an error without an answer rests on no source
    wordless = event_context.paused_message and (state.terminal_status or not remaining)
    shown = not view and not wordless and (state.terminal_status != "error" or event_context.sources is state.sources)
    sources = sources_plans(state.sources) if shown else None
    if wordless:
        await _attach_stopped(event_context, client)
    # This stop lists them, so a Stop pressed while it waits for Slack adds none
    event_context.sources = {}
    await stream.stop(
        markdown_text=None if view else remaining or None,
        chunks=state.resolve_all_pending(state.card_status()) or None,
        metadata=None if view else mark,
        blocks=sources or None,
    )
    if stream.dropped_blocks or (sources and stream.user_stopped):
        # The stop kept the answer without its blocks, or a Stop pressed just before ended it
        await attach_sources(client, event_context.channel, event_context.thread_ts, state.sources, stream.message)
    if view:
        if event_context.stopped or stream.user_stopped:
            # A sweep must not publish the view after the requester stopped it.
            ctx.runs.record_reply(mark)
            if not stream.ended:
                await clear_status(client, event_context.channel, event_context.thread_ts)
            return False
        await _post_view(client, ctx, event_context, view, after, mark, state.sources)
    ctx.runs.record_reply(mark)
    if (stream.delivered or view) and not state.terminal_status:
        await _record_checked_results(event_context, ctx, state.checked_results)
    if not stream.ended or state.terminal_status == "workflow_paused":
        await clear_status(client, event_context.channel, event_context.thread_ts)
    if state.terminal_status != "cancelled":
        await upload_response_media_async(client, state, event_context.channel, event_context.thread_ts)
    return False


async def _fail(
    error: BaseException,
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    state: StreamState,
    stream: Optional[SlackStream],
) -> None:
    log_error(
        f"Error streaming slack response [channel={event_context.channel}, thread={event_context.thread_ts}, "
        f"user={event_context.owner}]: {error}"
    )
    if stream is not None:
        try:
            await _stop_early(event_context, stream, chunks=state.resolve_all_pending("error") or None)
        except Exception:
            pass
        await _attach_stopped(event_context, client, stream)
        if stream.ended:
            # A terminal error event already shows in the stream, e.g. a workflow that raises after its error event
            if state.terminal_status != "error":
                await _reply(
                    client, ctx, event_context, run_error_reply(error, _ERROR_MESSAGE, _UNSUPPORTED_FILES_MESSAGE)
                )
            return
    await reply_error(error, event_context, client, ctx)


async def _close_at_shutdown(
    event_context: "EventContext", client: Any, state: StreamState, stream: Optional[SlackStream]
) -> None:
    """End the reply of a run this process stops following; only a run that ends with the process reads Stopped."""
    if stream is not None:
        with contextlib.suppress(Exception):
            if event_context.queued:
                # The ticket outlives this process, and its outcome is posted when it ends
                await stream.stop(chunks=state.resolve_all_pending("complete", suffix="continued below") or None)
            else:
                await _stop_early(
                    event_context,
                    stream,
                    markdown_text=f"\n{STOPPED_TEXT}",
                    chunks=state.resolve_all_pending("complete", suffix="stopped") or None,
                )
        if not event_context.queued:
            await _attach_stopped(event_context, client, stream)
    if stream is None or not stream.ended:
        await clear_status(client, event_context.channel, event_context.thread_ts)


async def reply_error(error: BaseException, event_context: "EventContext", client: Any, ctx: "SlackContext") -> None:
    """End the status and post the error reply for a failure with no stream to stop."""
    await clear_status(client, event_context.channel, event_context.thread_ts)
    try:
        await _reply(client, ctx, event_context, run_error_reply(error, _ERROR_MESSAGE, _UNSUPPORTED_FILES_MESSAGE))
    except Exception as e:
        log_error(f"Failed to post Slack error reply: {str(e)}")


async def run_event(
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    *,
    on_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> None:
    """Run the entity for one Slack message and render the reply."""
    parked = False
    try:
        if event_context.stopped or await _already_handled(ctx, event_context.run_id):
            return
        scope = (
            authorization_scope(lambda: event_context.authority)
            if event_context.authority is not None
            else contextlib.nullcontext()
        )
        with scope:
            # A message with no user (a bot's own post) in a channel has no human recipient, which a stream needs
            if ctx.streaming and (event_context.event.get("user") or event_context.event.get("channel_type") == "im"):
                parked = await _run_streaming(event_context, client, ctx, on_start=on_start)
            else:
                parked = await _run_non_streaming(event_context, client, ctx, on_start=on_start)
    finally:
        if not parked:
            ctx.runs.unregister(event_context.run_id)


async def _prepare(event_context: "EventContext", ctx: "SlackContext", client: Any) -> tuple:
    files, images, videos, audio, skipped = await download_event_files_async(
        ctx.token, event_context.event, ctx.max_file_size, ctx.ssl
    )
    message_text = await with_linked_messages(
        event_context.text, event_context.channel, client, event_context.event.get("attachments")
    )
    if skipped:
        message_text = f"[Skipped files: {', '.join(skipped)}]\n{message_text}"
    run_kwargs = _run_kwargs(event_context, ctx, (files, images, videos, audio))
    entity = ctx.entity
    if isinstance(entity, BaseExternalAgent) and entity.sandbox is not None:
        from agno.sandbox.media import encode_media

        try:
            encode_media(images=images, files=files)
        except ValueError as error:
            raise InputCheckError(_SANDBOX_FILES_MESSAGE.format(error=error)) from error
    return message_text, run_kwargs


async def _run_streaming(
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    retried: bool = False,
    *,
    on_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> bool:
    state = StreamState(entity_type=ctx.entity_type, entity_name=ctx.entity_name)
    stream: Optional[SlackStream] = None
    if event_context.thread_context is None:
        await start_status(
            client, event_context.channel, event_context.thread_ts, ctx.loading_text, ctx.loading_messages
        )
    try:
        message_text, run_kwargs = await _prepare(event_context, ctx, client)
        run_kwargs.update(stream=True, stream_events=True)
        if event_context.stopped:
            await clear_status(client, event_context.channel, event_context.thread_ts)
            return False
        stream = SlackStream(client, event_context, ctx)
        ctx.runs.set_stream(event_context.run_id, stream)
        ctx.runs.mark_started(event_context.run_id)
        events = _start_run(event_context, ctx, message_text, run_kwargs)
        await _render(events, event_context, client, ctx, state, stream, set_thread_title=True, on_start=on_start)
        return await _finish(event_context, client, ctx, state, stream)
    except SessionBusyError as e:
        # A native approval that expired unanswered is cancelled, and the message runs once more
        if not retried and await _cancel_expired_pause(ctx, event_context, e):
            return await _run_streaming(event_context, client, ctx, retried=True, on_start=on_start)
        await clear_status(client, event_context.channel, event_context.thread_ts)
        await _reply(client, ctx, event_context, await _busy_message(ctx, event_context, e))
        return False
    except asyncio.CancelledError:
        await _close_at_shutdown(event_context, client, state, stream)
        raise
    except Exception as e:
        await _fail(e, event_context, client, ctx, state, stream)
        return False
    finally:
        if stream is not None:
            stream.close()


async def _run_non_streaming(
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    retried: bool = False,
    *,
    on_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> bool:
    status_cleared = event_context.thread_context is not None
    if not status_cleared:
        await start_status(
            client, event_context.channel, event_context.thread_ts, ctx.loading_text, ctx.loading_messages
        )
    try:
        message_text, run_kwargs = await _prepare(event_context, ctx, client)
        if event_context.stopped:
            return False
        ctx.runs.mark_started(event_context.run_id)
        run = _start_run(event_context, ctx, message_text, run_kwargs)
        if inspect.isasyncgen(run):
            # A stored run is read back once its events end
            async for _ in run:
                pass
            response = await ctx.entity.aget_run_output(
                run_id=event_context.run_id, session_id=event_context.session_id
            )
        else:
            response = await run
        # The run started, not refused as busy
        if on_start is not None:
            await on_start()
        ctx.runs.mark_finished(event_context.run_id)
        if not response:
            return False
        if isinstance(ctx.entity, _REMOTE_TYPES) and isinstance(getattr(response, "run_id", None), str):
            await _rekey_remote(ctx, event_context, response.run_id)
        if event_context.stopped:
            if response.status == RunStatus.paused and getattr(response, "active_requirements", None):
                # The run paused before the cancel reached it; resolve the pause so it does not wait without a card
                ctx.runs.park_paused(event_context)
                await cancel_paused(event_context, client, ctx)
                status_cleared = True
            else:
                await _reply(client, ctx, event_context, STOPPED_TEXT)
            return False
        return await post_response(event_context, client, ctx, response, metadata=await live_reply_mark(event_context))
    except SessionBusyError as e:
        # A native approval that expired unanswered is cancelled, and the message runs once more
        if not retried and await _cancel_expired_pause(ctx, event_context, e):
            return await _run_non_streaming(event_context, client, ctx, retried=True, on_start=on_start)
        await _reply(client, ctx, event_context, await _busy_message(ctx, event_context, e))
        return False
    except Exception as e:
        log_error(f"Error processing slack event: {str(e)}")
        await _reply(client, ctx, event_context, run_error_reply(e, _ERROR_MESSAGE, _UNSUPPORTED_FILES_MESSAGE))
        return False
    finally:
        # No stopStream ends a non-streamed reply's status
        if not status_cleared:
            await clear_status(client, event_context.channel, event_context.thread_ts)


async def post_response(
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    response: Any,
    metadata: Optional[Dict[str, Any]] = None,
    strict: bool = False,
) -> bool:
    """Post a run's outcome as plain messages; returns True when the run paused on a card.

    ``metadata`` is a queued turn's reply mark, set on the message that ends the reply. ``strict`` raises
    when a pause could post neither its card nor the notice that stands in for it.
    """
    if event_context.thread_context is not None and skipped_reply(response):
        ctx.runs.record_reply(metadata)
        return False
    status = response.status
    if status == RunStatus.error:
        log_error(f"Error processing message: {response.content}")
        cause = getattr(response, "error_cause", None)
        # A run cut by a stopped server says so, as its stored run does; its content may be the draft it was cut in
        if getattr(cause, "value", cause) in _SERVER_STOPPED:
            message = WORKER_LOST_REPLY
        else:
            message = f"{_ERROR_MESSAGE} Please try again later."
        await _reply(client, ctx, event_context, message, metadata)
        ctx.runs.record_reply(metadata)
        return False
    if status == RunStatus.cancelled:
        await _reply(client, ctx, event_context, STOPPED_TEXT)
        return False

    content = str(response.content) if response.content else ""
    requirements = list(getattr(response, "active_requirements", None) or []) if status == RunStatus.paused else []
    sources = await answer_sources(ctx, response)
    if requirements and response.run_id:
        posted = await _post_answer(client, ctx, event_context, content, None, sources)
        # A run without a word of its own gets one from core, which rests on no source
        if sources and content != get_paused_content(response):
            event_context.sources, event_context.paused_message = sources, posted
        awaiting_ts = None
        try:
            awaiting = await client.chat_postMessage(
                channel=event_context.channel,
                thread_ts=event_context.thread_ts,
                text="\n".join(pause_labels(requirements)),
                **slack_delivery_kwargs(ctx.unfurl_links, ctx.unfurl_media, ctx.markdown),
            )
            awaiting_ts = awaiting.get("ts")
        except Exception as exc:
            log_error(f"[HITL] Non-streaming awaiting indicator failed: {exc}")
        card_ts = await post_pause_card(
            client,
            response,
            event_context.channel,
            event_context.thread_ts,
            awaiting_ts,
            owner=event_context.owner,
            unfurl_links=ctx.unfurl_links,
            unfurl_media=ctx.unfurl_media,
            mrkdwn=ctx.markdown,
            metadata=metadata,
            strict=strict,
        )
        ctx.runs.park_paused(event_context, card_ts=card_ts, awaiting_ts=awaiting_ts)
        if card_ts:
            ctx.runs.record_reply(metadata)
        return True
    if status == RunStatus.paused:
        # A paused workflow has no Slack card
        notice = f"{content}\n\n{WORKFLOW_PAUSED_TEXT}".strip()
        posted = await _post_answer(client, ctx, event_context, notice, None, sources)
        await attach_sources(client, event_context.channel, event_context.thread_ts, sources, posted)
        return False

    if getattr(response, "reasoning_content", None):
        rc = str(response.reasoning_content)
        await _reply(client, ctx, event_context, "*Reasoning:*\n> " + rc.replace("\n", "\n> "))
    head, view, after = (
        _split_view(response, content, sources)
        if ctx.generated_views and ctx.markdown and status == RunStatus.completed
        else (content, None, "")
    )
    if view:
        if head.strip():
            await _reply(client, ctx, event_context, head)
        await _post_view(client, ctx, event_context, view, after, metadata, sources)
    elif content.strip() and status == RunStatus.completed:
        posted = await _post_answer(client, ctx, event_context, content, metadata, sources)
        await attach_sources(client, event_context.channel, event_context.thread_ts, sources, posted)
    else:
        await _reply(client, ctx, event_context, content, metadata)
    ctx.runs.record_reply(metadata)
    if content.strip() and status == RunStatus.completed:
        await _record_checked_results(event_context, ctx, _checked_slack_results(response, event_context.thread_ts))
    await upload_response_media_async(client, response, event_context.channel, event_context.thread_ts)
    return False


async def _continued_events(
    ctx: "SlackContext",
    event_context: "EventContext",
    submitted: Any,
    tail_from: Optional[int],
    answered: Set[str],
    queued: bool = False,
) -> AsyncIterator[Any]:
    """Follow a stored run after its decision was delivered, without replaying what the thread already shows.

    ``queued`` is a run continued through its durable ticket, which is read from the queue's stream.
    """
    entity = ctx.entity
    on_queue = queued or tail_from is not None
    if on_queue:
        source = _queued_events(ctx, event_context, tail_from=tail_from)
    else:
        source = tail_stored(
            entity,
            event_context.run_id,
            event_context.session_id,
            event_context.user_id,
            len(submitted.events or []),
            answered,
        )
    continued = False
    finished = False
    async for event in source:
        name = _normalize_event(str(getattr(event, "event", "") or ""))
        if name == RunEvent.run_continued.value and (
            not answered or getattr(event, "external_agent_request_id", None) in answered
        ):
            continued = True
        # A stored run replays its first leg first; its text and its old pause card are already in the thread
        if not continued and name in _FIRST_LEG_EVENTS:
            continue
        finished = finished or _is_terminal(event, event_context.run_id)
        yield event
    if on_queue and not finished:
        yield await _stored_outcome(ctx, event_context)


async def _post_denial_cards(
    stream: SlackStream, state: StreamState, decisions: Optional[List[Any]], requirements: List["RunRequirement"]
) -> None:
    requirements_by_id = {r.id: r for r in requirements if r.id}
    for decision in decisions or []:
        req = requirements_by_id.get(decision.requirement_id)
        if req is None or decision.pause_type != "confirmation" or decision.approved is True:
            continue
        # A native harness reports the denied tool call as failed; its card closes as denied, not as an error
        if req.tool_execution is not None and req.tool_execution.tool_call_id:
            state.denied_tool_call_ids.add(req.tool_execution.tool_call_id)
        args_str = ", ".join(f"{k}={truncate(str(v), 40)}" for k, v in tool_args(req).items())
        title = truncate(f"Denied: {tool_name(req)}({args_str})" if args_str else f"Denied: {tool_name(req)}", 120)
        await stream.append(
            chunks=[
                {
                    "type": "task_update",
                    "id": f"approval:{decision.requirement_id}",
                    "title": title,
                    "status": "complete",
                }
            ]
        )


async def continue_run(
    event_context: "EventContext",
    client: Any,
    ctx: "SlackContext",
    requirements: List["RunRequirement"],
    *,
    decisions: Optional[List[Any]] = None,
    before_continue: Optional[Callable[[], Awaitable[None]]] = None,
    on_accepted: Optional[Callable[[], Awaitable[None]]] = None,
    clicker: Optional[str] = None,
) -> bool:
    """Continue a paused run with its resolved requirements and render the rest of the reply.

    The reply streams to ``clicker``, the user who decided, as the run's owner may be unknown after a restart.
    ``before_continue`` runs once the run may be continued and before anything resumes it; raising
    DecisionRefused there refuses the decision. A run a durable ticket owns is continued through that ticket,
    never in this process. Returns False when the continuation was accepted but could not be resumed; raises
    DecisionRefused when the run refuses the decision (a live native run, or a ticket that is not waiting for
    one), in which case the run was not resumed.
    """
    entity = ctx.entity
    state = StreamState(entity_type=ctx.entity_type, entity_name=ctx.entity_name)
    native = False
    queued = False
    submitted: Any = None
    tail_from: Optional[int] = None
    answered: Set[str] = set()
    try:
        run_output = None
        if hasattr(entity, "aget_run_output"):
            run_output = await entity.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        state.paused_content = str(getattr(run_output, "content", None) or "")
        # The message before the pause shows no sources, so the reply's last message links them too
        state.sources.update(event_context.sources)
        await answer_sources(ctx, run_output, state.sources)
        native = bool(getattr(entity, "_uses_native_hitl", False)) and live_native_run(run_output)
        if native:
            # Only the requests this click answers; earlier decisions of the run are history
            answered = set(hitl_state(run_output).get("pending") or [])
            tools = [r.tool_execution for r in requirements if r.tool_execution]
            if before_continue is not None:
                await before_continue()
            try:
                submitted, tail_from = await adeliver_native_decisions(
                    entity, run_output, tools, event_context.session_id, event_context.user_id
                )
            except (ValueError, TypeError, KeyError) as e:
                raise DecisionRefused() from e
        else:
            # A durable ticket for this run owns its continuation; Slack never runs it in this process
            try:
                await araise_if_ticket_owns_continue(
                    get_active_queue_worker(),
                    event_context.run_id,
                    component_type=ctx.entity_type,
                    component_id=getattr(entity, "id", None),
                )
            except HTTPException as e:
                # 409: the ticket owns the continuation; anything else could not check it, so the user retries
                if e.status_code != 409:
                    raise DecisionRefused(APPROVAL_NOT_RECORDED_MESSAGE) from e
                queued = True
            if before_continue is not None:
                await before_continue()
            if queued:
                tail_from = await _continue_ticket(ctx, event_context, requirements)
                event_context.queued = True
    except DecisionRefused:
        await _stopped_while_deciding(event_context, client, ctx)
        raise
    except Exception as e:
        # Nothing was accepted, so the card stays live
        log_error(f"[HITL] decision not recorded for run={event_context.run_id}: {e}")
        await _stopped_while_deciding(event_context, client, ctx)
        raise DecisionRefused(APPROVAL_NOT_RECORDED_MESSAGE) from e
    if on_accepted is not None:
        await on_accepted()

    # Set again by the first word of this reply
    if not event_context.paused_message:
        event_context.sources = {}
    ctx.runs.register(event_context)
    ctx.runs.mark_started(event_context.run_id)
    await start_status(client, event_context.channel, event_context.thread_ts, ctx.loading_text, ctx.loading_messages)
    stream = SlackStream(client, event_context, ctx, recipient_user_id=clicker)
    ctx.runs.set_stream(event_context.run_id, stream)
    parked = False
    scope = (
        authorization_scope(lambda: event_context.authority)
        if event_context.authority is not None
        else contextlib.nullcontext()
    )
    try:
        with scope:
            try:
                if native or queued:
                    events: Any = _continued_events(ctx, event_context, submitted, tail_from, answered, queued)
                else:
                    events = entity.acontinue_run(
                        run_id=event_context.run_id,
                        requirements=requirements,
                        session_id=event_context.session_id,
                        user_id=event_context.user_id,
                        stream=True,
                        stream_events=True,
                    )
                await _post_denial_cards(stream, state, decisions, requirements)
                await _render(events, event_context, client, ctx, state, stream, set_thread_title=False)
                parked = await _finish(event_context, client, ctx, state, stream)
            except asyncio.CancelledError:
                await _close_at_shutdown(event_context, client, state, stream)
                raise
            except Exception as e:
                await _fail(e, event_context, client, ctx, state, stream)
                if not stream.opened:
                    return False
            if not native and not queued:
                # Status-only stream sync, as the REST continue doors do; a stream-backend failure keeps the reply
                try:
                    await acomplete_continue_stream(
                        entity, event_context.run_id, event_context.session_id, only_if_tracked=True
                    )
                except Exception as e:
                    log_error(f"[HITL] continue stream sync failed for run={event_context.run_id}: {e}")
        return True
    finally:
        stream.close()
        if not parked:
            ctx.runs.unregister(event_context.run_id)


async def _continue_ticket(
    ctx: "SlackContext", event_context: "EventContext", requirements: List["RunRequirement"]
) -> Optional[int]:
    """Hand the decisions to the run's durable ticket; returns the stream index its continuation starts after.

    Raises DecisionRefused when the ticket does not take them: it is not waiting for a decision, or cannot hold these.
    """
    payload = continue_payload(ctx, requirements)
    if payload is None:
        raise DecisionRefused()
    scope = (
        authorization_scope(lambda: event_context.authority)
        if event_context.authority is not None
        else contextlib.nullcontext()
    )
    # The ticket carries the decider's authority to the worker that runs the continuation
    with scope:
        continued = await acontinue_via_queue(
            get_active_queue_worker(),
            event_context.run_id,
            payload,
            stream_requested=True,
            component_type=ctx.entity_type,
            component_id=getattr(ctx.entity, "id", None),
        )
    outcome = (continued or {}).get("outcome")
    if outcome == "queued":
        return (continued or {}).get("tail_from")
    # The ticket is between two writes of the leg that paused it, so the same click works a moment later
    if outcome == "settling":
        raise DecisionRefused(APPROVAL_NOT_RECORDED_MESSAGE)
    raise DecisionRefused()


async def _stopped_while_deciding(event_context: "EventContext", client: Any, ctx: "SlackContext") -> None:
    # A Stop that came while a decision was being submitted wins once the decision is refused: the card reads Stopped
    if not event_context.stopped:
        return
    card_ts, awaiting_ts = ctx.runs.parked_cards(event_context.run_id)
    await _freeze_card(client, event_context, card_ts, awaiting_ts)
    ctx.runs.unregister(event_context.run_id)


async def _freeze_card(
    client: Any,
    event_context: "EventContext",
    card_ts: Optional[str],
    awaiting_ts: Optional[str],
    text: str = "Stopped",
    notice: str = STOPPED_TEXT,
) -> None:
    await delete_awaiting_indicator(client, event_context.channel, awaiting_ts)
    if card_ts:
        blocks = [{"type": "context", "elements": [{"type": "mrkdwn", "text": notice}]}]
        await update_message(client, event_context.channel, card_ts, text, blocks)


async def aclose_runs(ctx: "SlackContext") -> None:
    """Finish or stop the in-flight runs, then freeze the cards of native approvals that ended with them."""
    await ctx.runs.aclose()
    # A native approval waits inside this process, so its run ends here and its card must not stay live
    if getattr(ctx.entity, "_uses_native_hitl", False):
        client = ctx.web()
        for event_context in ctx.runs.parked():
            try:
                run = await read_run(ctx.entity, event_context.run_id, event_context.session_id, event_context.user_id)
            except Exception as e:
                # Unreadable: the native run ends with this process either way, so the card is frozen
                log_error(f"[HITL] aget_run_output failed for run={event_context.run_id}: {e}")
                run = None
            # A run decided elsewhere (the AgentOS continue route) or already ended keeps its card
            if run is None or awaiting_decision(run):
                # The run is cancelled with its card, so a new message does not find it waiting for a decision
                await _cancel_run(ctx, event_context.run_id)
                card_ts, awaiting_ts = ctx.runs.parked_cards(event_context.run_id)
                await _freeze_card(client, event_context, card_ts, awaiting_ts)
            # FastAPI can run a router's shutdown handler twice, so a frozen card is not frozen again
            ctx.runs.unregister(event_context.run_id)


async def cancel_paused(event_context: "EventContext", client: Any, ctx: "SlackContext") -> None:
    """Cancel a run paused on a card through core's own continue: no model call, and the tool never runs."""
    entity = ctx.entity
    card_ts, awaiting_ts = ctx.runs.parked_cards(event_context.run_id)
    if hasattr(entity, "aget_run_output") and hasattr(entity, "acontinue_run"):
        run_output = await entity.aget_run_output(run_id=event_context.run_id, session_id=event_context.session_id)
        status = getattr(run_output, "status", None)
        if status != RunStatus.paused:
            # Decided elsewhere (the AgentOS continue route): a continue here would start a new run
            await _freeze_card(
                client, event_context, card_ts, awaiting_ts, NO_LONGER_ACTIVE_MESSAGE, NO_LONGER_ACTIVE_MESSAGE
            )
            return
        requirements = list(getattr(run_output, "active_requirements", None) or [])
        for requirement in requirements:
            if requirement.needs_confirmation:
                requirement.reject(_STOPPED_NOTE)
            elif requirement.needs_external_execution:
                requirement.set_external_execution_result(_STOPPED_NOTE)
        await _cancel_run(ctx, event_context.run_id)
        # A durable ticket's run ends with its ticket; a continue here would leave the ticket holding the session
        if not await cancel_paused_ticket(event_context.run_id):
            try:
                async for _ in entity.acontinue_run(
                    run_id=event_context.run_id,
                    requirements=requirements,
                    session_id=event_context.session_id,
                    user_id=event_context.user_id,
                    stream=True,
                    stream_events=True,
                ):
                    pass
            except Exception:
                # A Team with a pending admin approval refuses the continue; its run stays paused
                pass
    else:
        await _cancel_run(ctx, event_context.run_id)
    await _freeze_card(client, event_context, card_ts, awaiting_ts)
    await clear_status(client, event_context.channel, event_context.thread_ts)
    ctx.runs.unregister(event_context.run_id)


async def stop_runs(
    ctx: "SlackContext", client: Any, user: str, channel: str, thread_ts: str, streaming_message_ts: List[str]
) -> None:
    """Stop the runs a Slack Stop names: the one owning the stopped message, else every running one in the thread."""
    for event_context in ctx.runs.find(channel, thread_ts, streaming_message_ts):
        if not await can_act(ctx, user, event_context, client):
            # A Stop on the whole thread passes over other people's runs; only a Stop on this one says why
            if streaming_message_ts:
                message = _NOT_OWNER_STOP_MESSAGE.format(owner=event_context.owner)
                await post_ephemeral(client, channel, user, message, thread_ts)
                # Recorded as a refused POST .../runs/{run_id}/cancel would be
                await arecord_click(ctx, event_context, user, allowed=False, action="cancel", client=client)
            continue
        if not hasattr(ctx.entity, "acancel_run"):
            await post_ephemeral(client, channel, user, _CANNOT_STOP_MESSAGE, thread_ts)
            continue
        if event_context.queued and not await cancel_reaches(event_context.run_id):
            # Nothing here can stop it, so the thread must not say it stopped
            await post_ephemeral(client, channel, user, _STOP_ELSEWHERE_MESSAGE, thread_ts)
            continue
        await arecord_click(ctx, event_context, user, allowed=True, action="cancel", client=client)
        ctx.runs.record_stop(event_context.run_id)
        if ctx.runs.is_parked(event_context.run_id):
            # A Stop can land after the run paused; while a decision holds the claim, it stops as a live run
            if ctx.runs.claim_run(event_context.run_id):
                try:
                    await cancel_paused(event_context, client, ctx)
                    await _attach_stopped(event_context, client)
                finally:
                    ctx.runs.release_run(event_context.run_id)
                continue
        # Slack draws its own notice on the message whose Stop was pressed; any other reply says it stopped
        own_message = bool(set(streaming_message_ts).intersection(event_context.streaming_message_ts))
        await _stop_live(event_context, client, ctx, own_message)


async def _stop_live(event_context: "EventContext", client: Any, ctx: "SlackContext", own_message: bool) -> None:
    event_context.stopped = True
    # The cancel can end the run, and with it the reply, before this Stop writes its notice: whichever ends it does
    event_context.stop_notice = None if own_message else f"\n{STOPPED_TEXT}"
    # Only a run that started is cancelled: a cancel for an id that never ran would block its later rerun
    if ctx.runs.is_started(event_context.run_id) or ctx.runs.is_parked(event_context.run_id):
        await _cancel_run(ctx, event_context.run_id)
    stream = ctx.runs.stream_for(event_context.run_id)
    # A run without a stream ends its own status: the executor clears it before or after the entity run
    if stream is not None:
        handled = stream.closed
        try:
            await _stop_early(event_context, stream, markdown_text=event_context.stop_notice)
        except Exception as e:
            # The message is ended either way; the other runs of a thread-wide Stop still stop
            log_error(f"Failed to stop Slack stream for run {event_context.run_id}: {str(e)}")
        if not stream.ended:
            await clear_status(client, event_context.channel, event_context.thread_ts)
        if not handled:
            # The run ends only after the tool it is in, which can take minutes
            await _attach_stopped(event_context, client, stream)
