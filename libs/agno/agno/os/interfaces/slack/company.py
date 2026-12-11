"""Super Agent in Slack: a mapped Slack user's Company authority, and Task results posted back to the thread."""

from typing import Any, Dict, List, Optional, Tuple
from weakref import ReferenceType, ref

from agno.db.schemas.tasks import NEEDS_INPUT_MEANING, TASK_STATUS_MEANING, task_needs_input
from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.delivery import Key, ThreadDelivery
from agno.os.interfaces.slack.helpers import slack_delivery_kwargs
from agno.os.interfaces.slack.security import (
    UserDirectoryUnavailableError,
    arecord_task_read,
    resolve_principal_authorization,
    sender_roles,
)
from agno.utils.log import log_debug

# Slack message metadata event type that marks a Task attempt's result as posted
_RESULT_EVENT = "agno_task_result"
_RESULT_STATUSES = ("in_review", "done", "cancelled")
_RESULT_CHARS = 1500


class CompanyBridge:
    """The Company of the AgentOS whose Super Agent this Slack interface serves."""

    def __init__(self, agent_os: Any, deliver: bool = True):
        self._agent_os: ReferenceType[Any] = ref(agent_os)
        # Whether this interface posts Task results; one per bot token and users=/resolve_user_identity setting does
        self.deliver = deliver

    @property
    def agent_os(self) -> Any:
        return self._agent_os()

    @property
    def app(self) -> Any:
        return getattr(self.agent_os, "_company_app", None)

    async def proactive_thread(self, channel: str, thread_ts: str) -> Optional[Dict[str, Any]]:
        """The proactive thread a reply is in, as a run is given it, or None when the thread started otherwise."""
        agent_os = self.agent_os
        if agent_os is None:
            return None
        from agno.os.manager.proactive import _aproactive_thread

        return await _aproactive_thread(agent_os, channel, thread_ts)

    @property
    def db(self) -> Any:
        return getattr(self.agent_os, "_company_db", None)

    async def authorize(self, app: Any, principal: str, entity_id: str, roles: Optional[List[str]] = None) -> Any:
        """The platform authority of a principal to run Super Agent, with roles when given.

        None when no authorization applies (neither AgentOS authorization nor an RBAC middleware).
        Raises PermissionError when the principal is disabled or not allowed to run the entity.
        """
        return await resolve_principal_authorization(app, principal, "teams", entity_id, roles)


class TaskDelivery(ThreadDelivery):
    """Posts the result of each Task started from this Slack interface into its thread, once per attempt.

    After a restart the sweep starts a day back, so held results and results refused for lack of access
    are checked again.
    """

    title = "Task delivery"
    event_type = _RESULT_EVENT

    def __init__(self, ctx: SlackContext):
        super().__init__(ctx)
        self.company: CompanyBridge = ctx.company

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
        app = self.company.app
        latest = [entry for entry in row.get("transitions") or [] if entry.get("attempt")][-1]
        accepted = await self._accept(latest)
        if accepted is None:
            return True
        channel, thread_ts, user_id, message_ts = accepted
        client = self.ctx.web()
        # The run's user must have written the message that started it, in this thread, read from Slack
        if await self._message_author(client, channel, thread_ts, message_ts) != user_id:
            log_debug(f"Task {key[0]} was not started by a Slack message from its run's user; not posted")
            return True
        mark = {"task_id": key[0], "attempt": key[1]}
        # Never post without a completed check: a failed read is retried, not skipped past
        if await self._marked(client, channel, thread_ts, mark, latest.get("created_at")):
            return True
        # Access is checked again before a delayed post: a revoked person sees nothing more
        try:
            # A run user equal to a mapped principal counts as mapped; anyone else started with the default role
            mapped = self.ctx.users is not None and user_id in self.ctx.users.values()
            roles = [self.ctx.default_role] if self.ctx.default_role and not mapped else None
            if self.ctx.authorize_senders and not mapped:
                # The run's user is asked again as they are now, with the role they hold at this moment
                roles = await sender_roles(app, self.ctx.default_role, user_id)
            authority = await self.company.authorize(app, user_id, self.ctx.entity_id, roles)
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
            text=await self._message(row, latest),
            metadata={"event_type": _RESULT_EVENT, "event_payload": mark},
            **slack_delivery_kwargs(self.ctx.unfurl_links, self.ctx.unfurl_media, self.ctx.markdown),
        )
        # Recorded once posted, so a failed post that is retried is not recorded twice
        await arecord_task_read(app, user_id, key[0])
        return True

    async def _accept(self, attempt: Dict[str, Any]) -> Optional[Tuple[str, str, str, str]]:
        """The thread, principal and starting message of a Task attempt this Slack interface started, or None."""
        # Only the Super Agent start tool records requested_from, on the attempt its own call queued
        requested = attempt.get("requested_from") or {}
        session_id, run_id = requested.get("session_id"), requested.get("run_id")
        if not isinstance(session_id, str) or not isinstance(run_id, str):
            return None
        prefix = f"{self.ctx.entity_id}:"
        # Legacy "{entity_id}:{thread_ts}" sessions name no channel, so there is nowhere to post
        coordinates = session_id[len(prefix) :].split(":") if session_id.startswith(prefix) else []
        if len(coordinates) != 2 or not all(coordinates):
            return None
        session = await self.ctx.entity.aget_session(session_id=session_id)
        run = session.get_run(run_id) if session is not None else None
        if run is None or not run.user_id:
            return None
        # A run another interface started names no Slack message
        message_ts = (run.metadata or {}).get("slack_message_ts")
        if not isinstance(message_ts, str) or not message_ts:
            return None
        return coordinates[0], coordinates[1], run.user_id, message_ts

    async def _message_author(self, client: Any, channel: str, thread_ts: str, message_ts: str) -> Optional[str]:
        """The agno user id of the message's author, derived as for the event context; None outside the thread."""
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
            self.ctx.lookup_cache.set(key, sender)
        user, bot_id = sender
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

    async def _message(self, row: Dict[str, Any], attempt: Dict[str, Any]) -> str:
        from agno.os.routers.company.runs import _TaskStarter

        meaning = TASK_STATUS_MEANING.get(row["status"], row["status"])
        if task_needs_input(row) is not None:
            meaning = NEEDS_INPUT_MEANING
        heading = f"'{row.get('title')}' (Task {row['id']}, attempt {attempt['attempt']}): {meaning}"
        result = row.get("result") or {}
        if not result or result.get("run_id") != row.get("job_id"):
            return heading + "."
        lines = [f"{heading}; run {result.get('status')}."]
        content = result.get("content")
        if isinstance(content, str) and content.strip():
            lines.append(content[:_RESULT_CHARS])
            if len(content) > _RESULT_CHARS:
                lines.append("(Result shortened. The full result is on the Task in AgentOS.)")
        evidence = await _TaskStarter(self.company.agent_os).run_evidence(row)
        if evidence.get("evidence"):
            lines.append(f"Recorded evidence items: {len(evidence['evidence'])}.")
        if evidence.get("evidence_note"):
            lines.append(evidence["evidence_note"])
        return "\n".join(lines)


def _has_outcome(row: Dict[str, Any]) -> bool:
    """A Task finished or cancelled, or whose latest run ended in an error or a cancel while still in progress."""
    if row.get("status") in _RESULT_STATUSES:
        return True
    result = row.get("result") or {}
    return bool(result) and result.get("run_id") == row.get("job_id") and result.get("status") in ("ERROR", "CANCELLED")
