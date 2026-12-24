"""Outcomes a sweep posts into Slack threads: the sweep itself, and the replies of turns on the durable queue."""

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple

from agno.os.interfaces.slack.context import EventContext, SlackContext
from agno.os.interfaces.slack.durable import REPLY_EVENT, SLACK_KEY, reply_mark
from agno.os.interfaces.slack.executor import post_response
from agno.os.interfaces.slack.followups import skipped_reply
from agno.os.interfaces.slack.helpers import (
    clear_status,
    slack_error_code,
    slack_run_id,
    stop_streams,
    streaming_messages,
)
from agno.os.job_queue import get_active_queue_worker, store_serializes_sessions
from agno.run.base import RunStatus
from agno.utils.log import log_error, log_warning

_SWEEP_SECONDS = 5.0
_RETRY_MIN = 5.0
_RETRY_MAX = 300.0
# Failed deliveries retried per outcome before it is given up, so one outcome never holds the mark for good
_RETRY_LIMIT = 10
# Slack error codes that fail the same way on every attempt: the thread is gone or closed to this app
_PERMANENT_SLACK_ERRORS = frozenset({"channel_not_found", "is_archived", "not_in_channel", "thread_not_found"})
# Slack error code for a rate limit, e.g. from the backfill after a restart, which clears by itself
_RATE_LIMITED_ERROR = "ratelimited"
# After a restart, outcomes that ended this long ago are still delivered
_BACKFILL_SECONDS = 24 * 60 * 60
_PAGE_SIZE = 100
# Seconds each sweep re-covers before the last one started, for rows committed late with an earlier updated_at
_MARK_OVERLAP = 60

# After a restart, replies whose turn ended this long ago are still delivered: the outage and the grace, with room
_REPLY_BACKFILL_SECONDS = 60 * 60
# How long the process that follows a turn has to post its outcome before a sweep does
_REPLY_GRACE_SECONDS = 30
# Ticket states that are an outcome to post; a cancelled turn was stopped by someone, who needs no reply
_REPLY_STATUSES = ["completed", "failed", "paused"]
_STORED_OUTCOMES = (RunStatus.completed, RunStatus.paused, RunStatus.error, RunStatus.cancelled)

# What a sweep posts once: the id of the work, and which attempt of it
Key = Tuple[str, int]


async def _marked_message(
    client: Any, channel: str, thread_ts: str, event_type: str, mark: Dict[str, Any], since: Any
) -> Optional[Dict[str, Any]]:
    """Find the message carrying this marker, including its Slack timestamp."""
    cursor: Optional[str] = None
    while True:
        kwargs: Dict[str, Any] = {"channel": channel, "ts": thread_ts, "include_all_metadata": True}
        # Only replies after the work started can hold its marker
        if since:
            kwargs["oldest"] = str(since)
        if cursor:
            kwargs["cursor"] = cursor
        response = await client.conversations_replies(**kwargs)
        for message in response.get("messages") or []:
            metadata = message.get("metadata") or {}
            payload = metadata.get("event_payload") or {}
            if metadata.get("event_type") == event_type and all(
                payload.get(name) == value for name, value in mark.items()
            ):
                return message
        cursor = (response.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return None


class ThreadDelivery:
    """Posts each outcome of some work into the Slack thread that asked for it, once per attempt.

    Every few seconds it reads the rows updated since an in-memory high-water mark. A failed post or read
    is retried with backoff up to a retry limit and holds the mark; a rate-limited post retries without
    counting toward the limit, and permanent Slack errors (channel gone, bot removed) are given up at
    once. After a restart the mark starts a while back, so held outcomes are checked again. A posted
    outcome is marked with Slack message metadata, which is how a later sweep, here or in another
    process, knows it is in the thread. Delivery is at-least-once.
    """

    # Names the sweep in its logs
    title: str
    # Slack message metadata event type that marks an outcome as posted
    event_type: str
    backfill_seconds: int = _BACKFILL_SECONDS

    def __init__(self, ctx: SlackContext):
        self.ctx = ctx
        self._mark = int(time.time()) - self.backfill_seconds
        self._done: Dict[Key, int] = {}
        self._retry: Dict[Key, Tuple[float, float, int]] = {}
        self._task: Optional["asyncio.Task[None]"] = None

    async def start(self) -> None:
        """Start the polling loop as a background task."""
        # Only spawns: AgentOS startup awaits this, so every read and post happens inside the loop
        if self._task is None:
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        """Stop the polling loop."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _poll_loop(self) -> None:
        failing = self.title.lower().replace(" ", "_")
        while True:
            try:
                await self.sweep()
                self.ctx.failing.discard(failing)
            except asyncio.CancelledError:
                break
            except NotImplementedError as exc:
                log_warning(f"Slack {self.title} stopped: {exc}")
                break
            except Exception as exc:
                # Logged once until a sweep succeeds again, not every few seconds
                if failing not in self.ctx.failing:
                    log_error(f"Slack {self.title} sweep failed: {exc}")
                self.ctx.failing.add(failing)
            await asyncio.sleep(_SWEEP_SECONDS)

    async def sweep(self) -> None:
        """Deliver every outcome updated since the high-water mark."""
        started = int(time.time())
        held: Optional[int] = None
        page = 1
        while True:
            # Each read starts from the top, so a row a mid-sweep delete shifts onto an earlier page is not skipped
            limit = _PAGE_SIZE * 2 ** (page - 1)
            rows = await self._rows(limit)
            if rows is None:
                return
            below_mark = False
            for row in rows:
                updated = int(row.get("updated_at") or row.get("created_at") or 0)
                if updated < self._mark:
                    below_mark = True
                    break
                if not await self._deliver(row, updated):
                    held = updated if held is None else min(held, updated)
            if below_mark or len(rows) < limit:
                break
            page += 1
        # Rows seen again are skipped by the in-memory record or the Slack marker
        self._mark = (started if held is None else min(held, started)) - _MARK_OVERLAP
        self._done = {key: updated for key, updated in self._done.items() if updated >= self._mark}

    async def _deliver(self, row: Dict[str, Any], updated: int) -> bool:
        """Post one row's outcome if it is due. False while it waits: for a retry, or to be due."""
        key = self._key(row)
        if key is None or key in self._done:
            return True
        retry = self._retry.get(key)
        if retry is not None and retry[0] > time.monotonic():
            return False
        try:
            if not await self._post(row, key, updated):
                return False
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            code = slack_error_code(exc)
            failures = retry[2] if retry is not None else 0
            # A rate limit clears by itself, so it backs off without counting toward the retry limit
            if code != _RATE_LIMITED_ERROR:
                failures += 1
            if code in _PERMANENT_SLACK_ERRORS or failures > _RETRY_LIMIT:
                log_warning(f"Could not deliver {self._label(key)} to Slack, not retrying: {exc}")
                self._finish(key, updated)
                return True
            delay = min(retry[1] * 2, _RETRY_MAX) if retry is not None else _RETRY_MIN
            self._retry[key] = (time.monotonic() + delay, delay, failures)
            log_warning(f"Could not deliver {self._label(key)} to Slack, retrying in {delay:.0f}s: {exc}")
            return False
        self._finish(key, updated)
        return True

    def _finish(self, key: Key, updated: int) -> None:
        self._retry.pop(key, None)
        self._done[key] = updated

    async def _marked(self, client: Any, channel: str, thread_ts: str, mark: Dict[str, Any], since: Any) -> bool:
        """Whether a message in the thread since the work started already carries this outcome's marker."""
        return await _marked_message(client, channel, thread_ts, self.event_type, mark, since) is not None

    async def _rows(self, limit: int) -> Optional[List[Dict[str, Any]]]:
        """The ``limit`` most recently updated rows, newest first; None when there is nothing to read from."""
        raise NotImplementedError

    def _key(self, row: Dict[str, Any]) -> Optional[Key]:
        """What the row's outcome is posted once for; None for a row with no outcome of this interface."""
        raise NotImplementedError

    def _label(self, key: Key) -> str:
        raise NotImplementedError

    async def _post(self, row: Dict[str, Any], key: Key, updated: int) -> bool:
        """Post the row's outcome unless it is in the thread or must not be posted; False while it is not due."""
        raise NotImplementedError


class ReplyDelivery(ThreadDelivery):
    """Posts the outcome of each turn on the durable queue that the process following it did not post.

    The process that accepts a turn follows its ticket and posts the reply. When that process shuts down
    or dies first, the ticket still runs, on this replica or another, and its outcome is read here from
    the stored run: the answer, the error, or the approval card of a pause. A message that process left
    streaming is ended first.
    """

    title = "reply delivery"
    event_type = REPLY_EVENT
    backfill_seconds = _REPLY_BACKFILL_SECONDS

    async def _rows(self, limit: int) -> Optional[List[Dict[str, Any]]]:
        worker = get_active_queue_worker()
        if worker is None:
            return None
        rows, _ = await worker.store.list_jobs(
            status=_REPLY_STATUSES, limit=limit, page=1, sort_by="updated_at", sort_order="desc", raise_on_error=True
        )
        return rows

    def _key(self, row: Dict[str, Any]) -> Optional[Key]:
        slack = (row.get("payload") or {}).get(SLACK_KEY)
        if not isinstance(slack, dict):
            return None
        team_id, channel, message_ts = (str(slack.get(name) or "") for name in ("team_id", "channel", "message_ts"))
        # Only this interface gives a ticket the id of a Slack message, so no other door can name a thread to post in
        if row.get("id") != slack_run_id(team_id, self.ctx.entity_id, channel, message_ts, slack.get("choice")):
            return None
        return row["id"], int(row.get("attempt") or 0)

    def _label(self, key: Key) -> str:
        return f"the reply of run {key[0]} attempt {key[1]}"

    async def _post(self, row: Dict[str, Any], key: Key, updated: int) -> bool:
        run_id, attempt = key
        if self.ctx.runs.replied(run_id, attempt):
            return True
        # The process following the turn posts first: this one while the run is live here, another within the grace
        following = self.ctx.runs.find_run(run_id) is not None and not self.ctx.runs.is_parked(run_id)
        if following or time.time() - updated < _REPLY_GRACE_SECONDS:
            return False
        slack = row["payload"][SLACK_KEY]
        channel, thread_ts = slack["channel"], slack["thread_ts"]
        client = self.ctx.web()
        mark = reply_mark(run_id, attempt)
        if await self._marked(client, channel, thread_ts, mark["event_payload"], slack["message_ts"]):
            return True
        run = await self.ctx.entity.aget_run_output(run_id=run_id, session_id=row["session_id"])
        if run is None:
            return True
        if slack.get("followup") and skipped_reply(run):
            return True
        if run.status not in _STORED_OUTCOMES:
            raise RuntimeError(f"run {run_id} ended on the queue but its stored run is {run.status}")
        # A process that died mid-reply left its message streaming; it ends as at a shutdown, with the outcome below
        worker = get_active_queue_worker()
        # Only a queue that runs one turn of a session at a time tells a left message from another turn's live one
        if (
            worker is not None
            and row["payload"].get("serialize_session") is True
            and store_serializes_sessions(worker.store)
        ):
            followed = {
                ts
                for event_context in self.ctx.runs.find(channel, thread_ts)
                for ts in event_context.streaming_message_ts
            }
            # Closing a left message is cleanup, so a failure here does not hold the outcome
            try:
                left = await streaming_messages(client, channel, thread_ts, slack["message_ts"])
                # A later turn of the session streams only after this one ended
                await stop_streams(
                    client,
                    channel,
                    [message for message in left if float(message["ts"]) < updated and message["ts"] not in followed],
                    # Only an answer or an approval card below goes on from it; any other outcome ended it
                    "continued below" if run.status in (RunStatus.completed, RunStatus.paused) else "stopped",
                )
            except Exception as exc:
                log_warning(f"Could not close the messages left streaming before {self._label(key)}: {exc}")
        event_context = EventContext(
            run_id=run_id,
            session_id=row["session_id"],
            channel=channel,
            thread_ts=thread_ts,
            message_ts=slack["message_ts"],
            owner=slack.get("owner") or "",
            user_id=row.get("user_id") or "",
            entity_id=self.ctx.entity_id,
            team_id=slack.get("team_id") or None,
            # Someone who answered the run's card or wrote in the agent's own thread is told how it ended
            channel_message=slack.get("channel_message") is True
            and slack.get("takes_part") is not True
            and not getattr(run, "requirements", None),
            queued=True,
        )
        try:
            # An approval nobody was told about is tried again, so its ticket does not hold the session unseen
            await post_response(event_context, client, self.ctx, run, metadata=mark, strict=True)
        finally:
            # A card posted here is found again from the card itself, as after a restart
            self.ctx.runs.unregister(run_id)
        # A channel message not addressed to the agent never set a status
        if not event_context.channel_message:
            await clear_status(client, channel, thread_ts)
        return True
