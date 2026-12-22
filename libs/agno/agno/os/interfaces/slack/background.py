"""Deliver the outcome of a background run started by Super Agent in Slack."""

import json
import time
from typing import Any, Dict, List, Optional

from agno.os.interfaces.slack.company import _WorkDelivery
from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.delivery import Key
from agno.os.interfaces.slack.helpers import answer_sources, attach_sources, slack_run_id, thread_of_session
from agno.os.interfaces.slack.results import result_body, result_text
from agno.os.job_queue import QueueWorker
from agno.os.manager.linked_work import RUN_STATUS_MEANING, _SlackReceipts, aget_stored_run, run_entry, stored_run
from agno.run.background import _requester_listeners
from agno.run.base import RunContext

_OUTCOMES = {"completed": "COMPLETED", "failed": "ERROR", "cancelled": "CANCELLED", "paused": "PAUSED"}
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
        if work.get("kind") == "run" and work.get("status") in _OUTCOMES.values() and self._from_slack(requested):
            self._pending[work["id"]] = {
                "id": work["id"],
                "requested": requested,
                "updated_at": int(time.time()),
                # Local continuations have no queue attempt. Each pause must check its own Slack marker.
                "pause": time.time_ns() if work["status"] == "PAUSED" else 0,
            }

    async def _rows(self, limit: int) -> Optional[List[Dict[str, Any]]]:
        app = getattr(self.company.agent_os, "_manager_app", None)
        if app is None:
            return None
        worker = getattr(app.state, "queue_worker", None)
        rows = list(self._pending.values())
        if worker is not None:
            jobs, _ = await worker.store.list_jobs(
                status=list(_OUTCOMES),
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
        pause = int(row.get("attempt") or 1) if row.get("status") == "paused" else row.get("pause", 0)
        key = (row["id"], pause)
        if key in self._done:
            self._discard_notice(key)
        return key

    def _discard_notice(self, key: Key) -> None:
        # A continuation can finish while the previous pause is being posted.
        pending = self._pending.get(key[0])
        if pending is not None and pending["pause"] == key[1]:
            self._pending.pop(key[0])

    def _finish(self, key: Key, updated: int) -> None:
        self._discard_notice(key)
        super()._finish(key, updated)

    def _label(self, key: Key) -> str:
        return f"background run {key[0]}"

    async def _expired(self, parent_id: str, updated: int) -> bool:
        """Only abandon an orphaned receipt. A sibling tool can hold the parent open for hours."""
        from agno.run.cancel import aget_active_runs

        if time.time() - updated <= _RECEIPT_WAIT_SECONDS or parent_id in await aget_active_runs():
            return False
        worker = getattr(self.company.agent_os._manager_app.state, "queue_worker", None)
        if worker is not None:
            parent = await worker.store.get_job(parent_id, strict=True)
            if parent and parent["status"] in ("pending", "queued", "running"):
                return False
        return True

    async def _post(self, row: Dict[str, Any], key: Key, updated: int) -> bool:
        requested = row.get("requested") or QueueWorker._requested_from(row)
        assert requested is not None
        session_id, user_id = requested["session_id"], requested["user_id"]
        session = await self.ctx.entity.aget_session(session_id=session_id)
        parent = session.get_run(requested["run_id"]) if session else None
        # A short job can finish before the turn that launched it has saved its receipt.
        if parent is None or not parent.metadata:
            return await self._expired(requested["run_id"], updated)
        message_ts = parent.metadata.get("slack_message_ts")
        team_id = parent.metadata.get("slack_team_id") or ""
        thread_ts = parent.metadata.get("slack_thread_ts")
        channel = parent.metadata.get("slack_channel_id")
        # Older sessions only name the thread. New turns in them record the channel on the run.
        thread = thread_of_session(self.ctx.entity_id, session_id)
        if thread is not None:
            channel = channel or thread[0]
            if thread != (channel, thread_ts):
                return True
        elif session_id != f"{self.ctx.entity_id}:{thread_ts}":
            return True
        if (
            not message_ts
            or not channel
            or not thread_ts
            or parent.user_id != user_id
            or parent.run_id
            != slack_run_id(team_id, self.ctx.entity_id, channel, message_ts, parent.metadata.get("slack_choice"))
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
            return await self._expired(requested["run_id"], updated)
        client = self.ctx.web()
        if await self._message_author(client, channel, thread_ts, message_ts) != user_id:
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
            return await self._expired(requested["run_id"], updated)
        if not isinstance(result, dict):
            return True
        status = str(getattr(result["status"], "value", result["status"]))
        if status not in _OUTCOMES.values():
            return await self._expired(requested["run_id"], updated)
        paused = status == "PAUSED"
        if key[1] and not paused:
            # The run resumed while the pause notice was waiting. Its result has a separate key.
            return True
        if not key[1] and paused:
            return await self._expired(requested["run_id"], updated)
        receipts = _SlackReceipts(self.ctx.entity.db, session_id, thread_ts)
        mark = {"run_id": key[0]}
        if paused:
            # Never let a pause suppress a later pause or the final result, even after a restart.
            requirements = result["run_data"].get("requirements") or []
            requirement = requirements[-1].get("id") if requirements else None
            mark = {"paused_run_id": key[0], "requirement": requirement or str(result.get("updated_at"))}
        elif key[0] in await receipts.aread():
            return True
        if await self._marked(client, channel, thread_ts, mark, message_ts):
            if not paused:
                await receipts.arecord(key[0])
            return True
        # Errors can contain raw exceptions and a cancelled run can hold an unfinished draft.
        content = result["run_data"].get("content") if status == "COMPLETED" else None
        if paused:
            content = "Open the run in AgentOS to review the request and continue."
        elif status == "ERROR":
            content = "Check the run in AgentOS for details."
        elif content is not None and not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, default=str)
        text = result_text(
            self.ctx,
            f"{entry['component_id']} {RUN_STATUS_MEANING[status]}",
            content,
            "Full result in the AgentOS run.",
        )
        response = await client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            metadata={"event_type": self.event_type, "event_payload": mark},
            **result_body(self.ctx, text),
        )
        if status == "COMPLETED":
            sources = await answer_sources(self.ctx, result["run_data"])
            await attach_sources(client, channel, thread_ts, sources, response.get("message"))
        if not paused:
            await receipts.arecord(key[0])
        return True
