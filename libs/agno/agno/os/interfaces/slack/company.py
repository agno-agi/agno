"""Super Agent in Slack: a mapped Slack user's Company authority, and Task results posted back to the thread."""

from typing import Any, Dict, List, Optional, Tuple
from weakref import ReferenceType, ref

from agno.company.attention import decision_kind
from agno.db.schemas.service_accounts import SERVICE_ACCOUNT_PRINCIPAL_PREFIX
from agno.db.schemas.tasks import NEEDS_INPUT_KEY
from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.delivery import Key, ThreadDelivery, _marked_message
from agno.os.interfaces.slack.helpers import is_slack_session, thread_of_session
from agno.os.interfaces.slack.results import result_body, result_text
from agno.os.interfaces.slack.security import (
    ServiceAccountInvalidError,
    UserDirectoryUnavailableError,
    arecord_task_read,
    resolve_principal_authorization,
    sender_roles,
    service_account_authorization,
)
from agno.os.interfaces.slack.views import choice_owner
from agno.utils.log import log_debug

# Slack message metadata event type that marks a Task attempt's result as posted
_RESULT_EVENT = "agno_task_result"
_RESULT_STATUSES = ("in_review", "done", "cancelled")
# What became of the attempt, and what a reply in the thread can ask for; no reply line once the Task is closed
_OUTCOMES: Dict[str, Tuple[str, Optional[str]]] = {
    "in_review": ("Ready for review", "accept or request changes"),
    "needs_input": ("Needs your input", "answer it"),
    "failed": ("Failed", "retry it or ask what went wrong"),
    "stopped": ("Stopped", "start it again"),
    "done": ("Done", None),
    "cancelled": ("Cancelled", None),
}


class CompanyBridge:
    """The Company of the AgentOS whose Super Agent this Slack interface serves."""

    def __init__(self, agent_os: Any, delivery_owner: Optional["CompanyBridge"] = None):
        self._agent_os: ReferenceType[Any] = ref(agent_os)
        # Interfaces with the same bot and sender settings share one delivery loop.
        self._delivery_owner = delivery_owner
        self.deliver = delivery_owner is None

    @property
    def agent_os(self) -> Any:
        return self._agent_os()

    @property
    def report_background_runs(self) -> bool:
        manager = getattr(self.agent_os, "_manager", None)
        return manager is not None and manager.config.report_finished_work

    @property
    def decision_model(self) -> Any:
        """The decision model asked whether an untagged thread reply needs an answer; None when not set."""
        manager = getattr(self.agent_os, "_manager", None)
        return manager.config.decision_model if manager is not None else None

    @property
    def app(self) -> Any:
        return getattr(self.agent_os, "_company_app", None)

    async def proactive_thread(
        self, channel: str, thread_ts: str, message_ts: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """The proactive thread a reply is in, as a run is given it, or None when the thread started otherwise."""
        agent_os = self.agent_os
        if agent_os is None:
            return None
        from agno.os.manager.proactive import _aproactive_thread

        return await _aproactive_thread(agent_os, channel, thread_ts, message_ts)

    async def _proposal_thread(self, task: Dict[str, Any], token: str) -> Optional[Tuple[str, str]]:
        """The channel and post of Super Agent's proposal of a Task, when this bot may post its result there now."""
        agent_os = self.agent_os
        if agent_os is None:
            return None
        from agno.os.manager.proactive import _aproposal_thread

        found = await _aproposal_thread(agent_os, task)
        if found is None:
            return None
        destination, thread_ts = found
        ctx = destination.interface.ctx
        # Only the configured interface's delivery loop owns proposals. Other sender
        # mappings for this same bot may still deliver their own users' Tasks.
        if ctx.token != token or (ctx.company._delivery_owner or ctx.company) is not self:
            return None
        return str(destination.channel_id), thread_ts

    @property
    def db(self) -> Any:
        return getattr(self.agent_os, "_company_db", None)

    async def authorize(self, app: Any, principal: str, entity_id: str, roles: Optional[List[str]] = None) -> Any:
        """The platform authority of a principal to run Super Agent, with roles when given.

        None when no authorization applies (neither AgentOS authorization nor an RBAC middleware).
        Raises PermissionError when the principal is disabled or not allowed to run the entity.
        """
        return await resolve_principal_authorization(app, principal, "teams", entity_id, roles)


class _WorkDelivery(ThreadDelivery):
    """Resolve the original Slack sender again before sharing a result with a thread."""

    def __init__(self, ctx: SlackContext):
        super().__init__(ctx)
        self.company: CompanyBridge = ctx.company

    async def _authority(self, app: Any, user_id: str) -> Any:
        # Another app's run is its service account's, so that account is read again, as authorize_service_account does
        if self.ctx.allowed_apps is not None and user_id.startswith(SERVICE_ACCOUNT_PRINCIPAL_PREFIX):
            authority = await service_account_authorization(app, user_id.removeprefix(SERVICE_ACCOUNT_PRINCIPAL_PREFIX))
            if authority is None:
                raise ServiceAccountInvalidError("Service account is missing, revoked or expired")
            return authority
        # A run user equal to a mapped principal counts as mapped; anyone else started with the default role
        mapped = self.ctx.users is not None and user_id in self.ctx.users.values()
        roles = [self.ctx.default_role] if self.ctx.default_role and not mapped else None
        if self.ctx.authorize_senders and not mapped:
            # The run's user is asked again as they are now, with the role they hold at this moment
            roles = await sender_roles(app, self.ctx.default_role, user_id)
        return await self.company.authorize(app, user_id, self.ctx.entity_id, roles)

    async def _bot_user_id(self) -> str:
        """This bot's Slack user id, read from Slack when no inbound request has set it yet."""
        # Backfill can precede the first inbound request that normally populates both bot IDs.
        if not self.ctx.bot_user_id:
            auth = await self.ctx.web().auth_test()
            if not auth.get("user_id"):
                raise RuntimeError("Slack did not return the bot user ID")
            self.ctx.bot_id = auth.get("bot_id")
            self.ctx.bot_user_id = auth["user_id"]
        return self.ctx.bot_user_id

    async def _message_author(self, client: Any, channel: str, thread_ts: str, message_ts: str) -> Optional[str]:
        """The agno user id of the message's author, derived as for the event context; None outside the thread."""
        from agno.os.service_accounts import get_principal

        key = f"message_author:{channel}:{message_ts}"
        sender = self.ctx.lookup_cache.get(key)
        if sender is None:
            response = await client.conversations_replies(
                channel=channel, ts=thread_ts, oldest=message_ts, latest=message_ts, inclusive=True
            )
            message = next((m for m in response.get("messages") or [] if m.get("ts") == message_ts), None)
            if message is None:
                return None
            sender = (message.get("user") or "", message.get("bot_id") or "")
            owner = choice_owner(message)
            if owner and sender[0] and sender[0] == await self._bot_user_id():
                # A choice on this bot's generated view is a turn of the person the view was offered to
                sender = (owner, "")
            self.ctx.lookup_cache.set(key, sender)
        user, bot_id = sender
        mapped = self.ctx.users is not None and (user or bot_id) in self.ctx.users
        # Another app allowed_apps lists runs as its service account, so it is told from a person as authorize_app does
        if self.ctx.allowed_apps is not None and bot_id and not mapped:
            member = await self.ctx.lookup_cache.member(client, user) if user else None
            if user and member is None:
                raise RuntimeError(f"Could not resolve Slack sender {user}")
            if member is None or member.get("is_bot"):
                bot = await self.ctx.lookup_cache.bot(client, bot_id)
                if bot is None:
                    raise RuntimeError(f"Could not resolve Slack sender {bot_id}")
                name = self.ctx.allowed_apps.get(bot.get("app_id") or "")
                return get_principal(name) if name else None
        # A member users= leaves out is derived as without users= when a default role is set, or when
        # each sender runs as their own user
        unmapped_run = self.ctx.default_role is not None or self.ctx.authorize_senders
        if self.ctx.users is not None and ((user or bot_id) in self.ctx.users or not unmapped_run):
            return self.ctx.users.get(user or bot_id)
        if self.ctx.resolve_user_identity:
            sender_id = user or bot_id
            # A user-token post carries both ids; the human is the sender, as for the event context
            if user:
                resolved_id, display_name = await self.ctx.lookup_cache.user_identity(client, user)
            else:
                resolved_id, display_name = await self.ctx.lookup_cache.bot_identity(client, bot_id)
            # A failed users.info or bots.info falls back to the raw id: retry rather than refuse the Task
            if resolved_id == sender_id and display_name is None:
                raise RuntimeError(f"Could not resolve Slack sender {sender_id}")
            return resolved_id
        return user or bot_id or None


class TaskDelivery(_WorkDelivery):
    """Posts the result of each Task attempt in one Slack thread, once per attempt.

    An attempt started from this Slack interface reports to the thread that started it. An attempt no
    Slack thread started reports under Super Agent's own post proposing the Task, when there is one in
    the proactive channel. Any other result is left to the proactive check.

    After a restart the sweep starts a day back, so held results and results refused for lack of access
    are checked again.
    """

    title = "Task delivery"
    event_type = _RESULT_EVENT

    async def _rows(self, limit: int) -> Optional[List[Dict[str, Any]]]:
        from agno.company.execution import _call

        if self.company.db is None or self.company.app is None:
            return None
        rows, _ = await _call(
            self.company.db, "get_tasks", limit=limit, page=1, sort_by="updated_at", sort_order="desc"
        )
        return rows

    def _key(self, row: Dict[str, Any]) -> Optional[Key]:
        attempts = [entry for entry in row.get("transitions") or [] if entry.get("attempt")]
        if not attempts or not _has_outcome(row):
            return None
        return row["id"], attempts[-1]["attempt"]

    def _label(self, key: Key) -> str:
        return f"Task {key[0]} attempt {key[1]}"

    async def _post(self, row: Dict[str, Any], key: Key, updated: int) -> bool:
        from agno.os.manager.proactive import _achannel_has_attempt

        latest = [entry for entry in row.get("transitions") or [] if entry.get("attempt")][-1]
        started_from = (latest.get("requested_from") or {}).get("session_id")
        if not is_slack_session(self.ctx.entity_id, started_from):
            return await self._post_under_proposal(row, key, latest)
        app = self.company.app
        accepted = await self._accept(latest)
        if accepted is None:
            return True
        channel, thread_ts, user_id, message_ts = accepted
        client = self.ctx.web()
        # The run's user must have written the message that started it, in this thread, read from Slack
        if await self._message_author(client, channel, thread_ts, message_ts) != user_id:
            log_debug(f"Task {key[0]} was not started by a Slack message from its run's user; not posted")
            return True
        mark = _mark(key[0], key[1])
        # Never post without a completed check: a failed read is retried, not skipped past
        if await self._marked(client, channel, thread_ts, mark, latest.get("created_at")):
            return True
        # A late sweep may follow a fallback in the same channel.
        if await _achannel_has_attempt(self.company.agent_os, channel, key[0], key[1]):
            return True
        # Access is checked again before a delayed post: a revoked person sees nothing more
        try:
            authority = await self._authority(app, user_id)
            if authority is not None:
                await authority.arequire("tasks", "read")
        except Exception as exc:
            await arecord_task_read(app, user_id, key[0], exc)
            # A check that could not be made is retried with backoff, as a failed read is; a refusal is final
            if not isinstance(exc, PermissionError) or isinstance(exc, UserDirectoryUnavailableError):
                raise
            log_debug(f"Task {key[0]} result not posted to Slack: {exc}")
            return True
        await client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            metadata={"event_type": _RESULT_EVENT, "event_payload": mark},
            **result_body(self.ctx, await self._message(row, channel)),
        )
        # Recorded once posted, so a failed post that is retried is not recorded twice
        await arecord_task_read(app, user_id, key[0])
        return True

    async def _post_under_proposal(self, row: Dict[str, Any], key: Key, attempt: Dict[str, Any]) -> bool:
        """Post the result of an attempt no Slack thread started under Super Agent's post proposing the Task."""
        from agno.company.execution import _call
        from agno.os.manager.proactive import _aproject_stops

        # No person asked there, so the place is checked: the proactive channel as it is now, and a Task it may show
        thread = await self.company._proposal_thread(row, self.ctx.token)
        if thread is None:
            return True
        channel, thread_ts = thread
        client = self.ctx.web()
        mark = _mark(key[0], key[1])
        if await self._marked(client, channel, thread_ts, mark, attempt.get("created_at")):
            return True
        body = result_body(self.ctx, await self._message(row, channel, calm=True))
        # The Task may have been deleted or changed while we read Slack and the run.
        # Let the next sweep check a changed Task again with its current outcome and destination.
        current = await _call(self.company.db, "get_task", key[0])
        if current is None or current.get("deleted_at") is not None:
            return True
        if current != row:
            return False
        # Cancelling the Project leaves its Tasks unchanged.
        if await _aproject_stops(self.company.db, current, decision_kind(current) or "closed") is not None:
            return True
        await client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            metadata={"event_type": _RESULT_EVENT, "event_payload": mark},
            # A proposal started outside Slack may have no followers. Surface decisions
            # in the channel while keeping the conversation under the original proposal.
            reply_broadcast=_outcome(row) in ("in_review", "needs_input", "failed"),
            **body,
        )
        return True

    async def _accept(self, attempt: Dict[str, Any]) -> Optional[Tuple[str, str, str, str]]:
        """The thread, principal and starting message of a Task attempt this Slack interface started, or None."""
        # Only the Super Agent start tool records requested_from, on the attempt its own call queued
        requested = attempt.get("requested_from") or {}
        session_id, run_id = requested.get("session_id"), requested.get("run_id")
        if not isinstance(session_id, str) or not isinstance(run_id, str):
            return None
        thread = thread_of_session(self.ctx.entity_id, session_id)
        if thread is None:
            return None
        session = await self.ctx.entity.aget_session(session_id=session_id)
        run = session.get_run(run_id) if session is not None else None
        if run is None or not run.user_id:
            return None
        # A run another interface started names no Slack message
        message_ts = (run.metadata or {}).get("slack_message_ts")
        if not isinstance(message_ts, str) or not message_ts:
            return None
        return thread[0], thread[1], run.user_id, message_ts

    async def _message(self, row: Dict[str, Any], channel: str, calm: bool = False) -> str:
        """The result as a person reads it: what became of the Task, the worker's reply, and how to respond. The attempt stays in metadata.

        calm takes out of the title and the worker's words what Slack turns into a notification.
        """
        from agno.os.routers.company.runs import _TaskStarter

        result = row.get("result") or {}
        # A result an earlier run saved says nothing about this attempt
        if result.get("run_id") != row.get("job_id"):
            result = {}
        outcome = _outcome(row)
        status, reply = _OUTCOMES[outcome]
        said = _calm if calm else str
        heading = f"{status} · {said(row.get('title') or 'Task')}"
        content = result.get("content")
        if isinstance(content, str):
            content = said(content)
        question = result.get(NEEDS_INPUT_KEY) if outcome == "needs_input" else None
        # Keep the question visible even when it comes after a long progress report.
        if isinstance(question, str) and question.strip():
            content = said(question.strip())
        parts = [
            result_text(
                self.ctx, heading, content, "Full result on the Task in AgentOS.", shorten=outcome != "needs_input"
            )
        ]
        # A run that was read and recorded nothing says so; a run that recorded work, or was not read, adds no line
        if result and (await _TaskStarter(self.company.agent_os).run_evidence(row)).get("evidence") == []:
            parts.append("The run recorded no commands, tool calls or files.")
        if reply is not None:
            mention = None
            if not channel.startswith("D"):
                mention = await self._bot_user_id()
            parts.append(f"Reply in this thread{f' with <@{mention}>' if mention else ''} to {reply}.")
        return "\n\n".join(parts)


def _calm(text: Any) -> str:
    """The text without what Slack turns into a notification, as a proactive post is sent."""
    from agno.os.manager.proactive import _PING_TOKEN, _PING_WORD

    calm, before = str(text), ""
    while calm != before:
        # Again until nothing changes: removing one token can leave another behind
        before, calm = calm, _PING_WORD.sub("", _PING_TOKEN.sub("", calm))
    return calm


async def _result_ts(
    client: Any, channel: str, thread_ts: str, task_id: str, attempt: Any, since: Any
) -> Optional[str]:
    """The Slack timestamp of this attempt's result in the thread, if posted."""
    message = await _marked_message(client, channel, thread_ts, _RESULT_EVENT, _mark(task_id, attempt), since)
    return message.get("ts") if message else None


def _mark(task_id: str, attempt: Any) -> Dict[str, Any]:
    return {"task_id": task_id, "attempt": attempt}


def _outcome(row: Dict[str, Any]) -> str:
    """What became of the Task's latest attempt, as a key of _OUTCOMES."""
    if row["status"] in ("done", "cancelled"):
        return row["status"]
    if (row.get("result") or {}).get("run_id") != row.get("job_id"):
        return "in_review"
    if (row.get("result") or {}).get("status") == "CANCELLED":
        return "stopped"
    return decision_kind(row) or "in_review"


def _has_outcome(row: Dict[str, Any]) -> bool:
    """A Task finished or cancelled, or whose latest run ended in an error or a cancel while still in progress."""
    if row.get("status") in _RESULT_STATUSES:
        return True
    # A move back to Backlog or Ready can retain the old run, but closes its decision.
    if row.get("status") != "in_progress":
        return False
    result = row.get("result") or {}
    return bool(result) and result.get("run_id") == row.get("job_id") and result.get("status") in ("ERROR", "CANCELLED")
