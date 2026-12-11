"""Deliver the outcome of a background run started by Super Agent in Slack."""

import re
import time
from typing import Any, Dict, List, Optional

from agno.os.interfaces.slack.company import _WorkDelivery
from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.delivery import Key
from agno.os.interfaces.slack.helpers import slack_run_id
from agno.os.job_queue import QueueWorker
from agno.os.manager.linked_work import RUN_STATUS_MEANING, aget_stored_run, run_entry, stored_run
from agno.run.background import _requester_listeners
from agno.run.base import RunContext

_TERMINAL = {"completed": "COMPLETED", "failed": "ERROR", "cancelled": "CANCELLED"}
# Give the parent turn and its linked-work receipt time to reach storage.
_RECEIPT_WAIT_SECONDS = 300


class BackgroundDelivery(_WorkDelivery):
    """Collect local completions and recover durable ones after a restart. Both use the same Slack marker."""

    title = "background run delivery"
    event_type = "agno_background_result"

    def __init__(self, ctx: SlackContext):
        super().__init__(ctx)
        self._pending: Dict[str, Dict[str, Any]] = {}

    async def start(self) -> None:
        if self._task is None:
            _requester_listeners.append(self._notice)
        await super().start()

    async def stop(self) -> None:
        if self._notice in _requester_listeners:
            _requester_listeners.remove(self._notice)
        await super().stop()

    def _from_slack(self, requested: Dict[str, Any]) -> bool:
        return (
            requested.get("team_id") == self.ctx.entity_id
            and str(requested.get("session_id")).startswith(self.ctx.entity_id + ":")
            and bool(requested.get("run_id") and requested.get("user_id"))
            and requested.get("reports_shown") is False
        )

    async def _notice(self, requested: Dict[str, Any], work: Dict[str, Any], authority: Any = None) -> None:
        if work.get("kind") == "run" and work.get("status") in _TERMINAL.values() and self._from_slack(requested):
            self._pending[work["id"]] = {"id": work["id"], "requested": requested, "updated_at": int(time.time())}

    async def _rows(self, limit: int) -> Optional[List[Dict[str, Any]]]:
        app = getattr(self.company.agent_os, "_manager_app", None)
        if app is None:
            return None
        worker = getattr(app.state, "queue_worker", None)
        rows = list(self._pending.values())
        if worker is not None:
            jobs, _ = await worker.store.list_jobs(
                status=list(_TERMINAL),
                limit=limit,
                page=1,
                sort_by="updated_at",
                sort_order="desc",
                raise_on_error=True,
            )
            # Keep unrelated rows for the sweep's pagination and high-water mark.
            rows.extend(jobs)
        return sorted(rows, key=lambda row: row.get("updated_at") or row.get("created_at") or 0, reverse=True)[:limit]

    def _key(self, row: Dict[str, Any]) -> Optional[Key]:
        if (row.get("payload") or {}).get("company_task_id"):
            return None
        requested = row.get("requested") or QueueWorker._requested_from(row)
        if not requested or not self._from_slack(requested):
            return None
        key = (row["id"], 0)
        if key in self._done:
            self._pending.pop(key[0], None)
        return key

    def _finish(self, key: Key, updated: int) -> None:
        self._pending.pop(key[0], None)
        super()._finish(key, updated)

    def _label(self, key: Key) -> str:
        return f"background run {key[0]}"

    async def _post(self, row: Dict[str, Any], key: Key, updated: int) -> bool:
        requested = row.get("requested") or QueueWorker._requested_from(row)
        assert requested is not None
        session_id, user_id = requested["session_id"], requested["user_id"]
        parts = session_id.split(":")
        if len(parts) != 3:
            return True
        _, channel, thread_ts = parts
        session = await self.ctx.entity.aget_session(session_id=session_id)
        parent = session.get_run(requested["run_id"]) if session else None
        # A short job can finish before the turn that launched it has saved its receipt.
        if parent is None or not parent.metadata:
            return time.time() - updated > _RECEIPT_WAIT_SECONDS
        message_ts = parent.metadata.get("slack_message_ts")
        team_id = parent.metadata.get("slack_team_id") or ""
        if (
            not message_ts
            or parent.metadata.get("slack_thread_ts") != thread_ts
            or parent.user_id != user_id
            or parent.run_id != slack_run_id(team_id, self.ctx.entity_id, channel, message_ts)
        ):
            return True
        context = RunContext(
            run_id=parent.run_id,
            session_id=session_id,
            user_id=user_id,
            session_state=(session.session_data or {}).get("session_state") or {},
        )
        entry = run_entry(context, key[0])
        if entry is None:
            return time.time() - updated > _RECEIPT_WAIT_SECONDS
        client = self.ctx.web()
        if await self._message_author(client, channel, thread_ts, message_ts) != user_id:
            return True
        mark = {"run_id": key[0]}
        if await self._marked(client, channel, thread_ts, mark, message_ts):
            return True
        agent_os = self.company.agent_os
        try:
            authority = await self._authority(agent_os._manager_app, user_id)
            if authority is not None:
                await authority.arequire(f"{entry['component_type']}s", "run", entry["component_id"])
        except PermissionError:
            return True
        stores = (agent_os.dbs or {}).get(entry.get("db_id")) or [agent_os.db]
        result = stored_run(entry, await aget_stored_run(stores, key[0]), context)
        if result is None:
            return time.time() - updated > _RECEIPT_WAIT_SECONDS
        if not isinstance(result, dict):
            return True
        status = str(getattr(result["status"], "value", result["status"]))
        if status not in _TERMINAL.values():
            return time.time() - updated > _RECEIPT_WAIT_SECONDS
        await client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=_result_text(entry["component_id"], status, result["run_data"].get("content")),
            metadata={"event_type": self.event_type, "event_payload": mark},
            mrkdwn=False,
            unfurl_links=False,
            unfurl_media=False,
        )
        return True


def _result_text(component: str, status: str, content: Any) -> str:
    """Keep a pull request link even when the coding agent ends a long report with it."""
    text = f"{component} {RUN_STATUS_MEANING[status]}."
    if isinstance(content, str) and content.strip():
        result = content.strip()
        if len(result) > 2800:
            link = re.search(r"https://github[.]com/[\w.-]+/[\w.-]+/pull/\d+", result)
            result = result[:2800] + "…"
            if link and link.group() not in result:
                result += "\n" + link.group()
        text += "\n" + result
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
