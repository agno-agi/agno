"""The rule every subscription follows, whatever system sends the events.

A Source that subscribes receives events from its system as they happen. Every system has an
item its events are about: an issue for GitHub, a thread for a chat channel. One rule applies:

- An event about an item the Goal has no Task for proposes a Task in the Goal's Backlog, when the
  event can start work.
- An event about an item that has a Task is recorded on that Task: added to a file in the Task's
  folder, which is attached to the Task so its next run is given it.

An event that ends the item cancels a Task nobody accepted yet, and one that resumes it returns
such a Task to Backlog. Accepted work is left for a person.

A proposed Task waits in Backlog for a person. The exception is a Source that a Routine's auto-accept
policy names in its source_ids: that policy is a person's decision that proposals from the Source
run with no one in between, so the Task is proposed under the Routine, in a Project of its own, and
the policy accepts and runs it as it does the Routine's own proposals.

A subclass names its Source type and its events, and says how one of its events maps to an item.
"""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from agno.db.base import AsyncBaseDb
from agno.utils.log import log_debug, log_warning

ORIGIN = "subscription"
_ACTIVITY_ENTRIES = 100
_SOURCE_PAGE = 100


def clip(text: Any, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " [...]"


def quoted(text: str) -> str:
    return "\n".join("  > " + line for line in text.splitlines()) if text else ""


@dataclass(frozen=True)
class Occurrence:
    """One event of a system, in the terms every subscription shares."""

    # The event's name, as a Source lists it in subscribe, such as "issues.opened".
    kind: str
    # The reference of the Sources the event belongs to, such as "owner/repo".
    reference: str
    # The delivery the event arrived in. A delivery is recorded once.
    delivery_id: str
    # Who caused the event.
    sender: str
    # What the event is about, as its system sent it.
    item: Dict[str, Any]
    # The item's path in its Source's index, such as "issues/7".
    path: str
    # The item's page, which is a Task's evidence link.
    link: str
    # What a person reads in the Task's activity for this event, without the time.
    summary: str
    # What was written with the event, such as a comment's text. It is information, not an instruction.
    text: str = ""


class Subscription(ABC):
    """Give the events of one system to the Goals whose Sources subscribe to them.

    ``db`` is the Company database, and ``schedule_db`` the one that stores Routines when it is another.
    ``ahandle`` takes the system's own event, so it is the handler its interface calls.
    """

    # The Source type whose Sources this subscription serves.
    type: str
    # Every event a Source of this type can subscribe to.
    events: Tuple[str, ...]
    # The events that propose a Task for an item the Goal does not track yet.
    proposing: Tuple[str, ...] = ()
    # The events that end an item, and those that resume it.
    closing: Tuple[str, ...] = ()
    reopening: Tuple[str, ...] = ()
    # The file in a Task's folder that keeps what the system sent about its item.
    activity_file: str

    def __init__(self, db: Any, schedule_db: Any = None):
        self.db = db
        # Where Routines are stored, when it is not the Company database.
        self.schedule_db = schedule_db if schedule_db is not None else db

    @abstractmethod
    def occurrence(self, event: Any) -> Optional[Occurrence]:
        """The system's event in shared terms, or None when it is about no item."""

    @abstractmethod
    def subscribed(self, source: Dict[str, Any]) -> List[str]:
        """The events this Source subscribes to."""

    @abstractmethod
    def same_reference(self, source: Dict[str, Any], reference: str) -> bool:
        """Whether an event with this reference belongs to this Source."""

    @abstractmethod
    def identity(self, source: Dict[str, Any], occurrence: Occurrence) -> str:
        """The dedupe key of the Task that tracks the item in the Source's Goal."""

    @abstractmethod
    def refusal(self, source: Dict[str, Any], occurrence: Occurrence) -> Optional[str]:
        """Why the Source does not propose this item, or None when it does."""

    @abstractmethod
    def remember(self, source: Dict[str, Any], run_id: str, occurrence: Occurrence) -> None:
        """Keep the item the event carried, so reading it as evidence asks the system for nothing."""

    @abstractmethod
    def proposal(self, occurrence: Occurrence) -> Dict[str, str]:
        """The title and brief of the Task proposed for the item."""

    @abstractmethod
    def activity_header(self, occurrence: Occurrence) -> str:
        """The first lines of a Task's activity file."""

    def project_name(self, source: Dict[str, Any]) -> str:
        """The Project that holds the Source's Tasks when a Routine's policy accepts them."""
        return str(source["reference"])

    def _manager(self) -> Any:
        from agno.company.manager import AsyncCompanyManager, CompanyManager

        return AsyncCompanyManager(self.db) if isinstance(self.db, AsyncBaseDb) else CompanyManager(self.db)

    async def _manage(self, method: str, *args: Any, **fields: Any) -> Any:
        manager = self._manager()
        if isinstance(self.db, AsyncBaseDb):
            return await getattr(manager, method)(*args, **fields)
        return await asyncio.to_thread(lambda: getattr(manager, method)(*args, **fields))

    async def _file(self, method: str, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        from agno.company.files import CompanyFiles

        files = CompanyFiles(self.db)
        if isinstance(self.db, AsyncBaseDb):
            return await getattr(files, "a" + method)(*args, **kwargs)
        return await asyncio.to_thread(getattr(files, method), *args, **kwargs)

    async def _sources(self, occurrence: Occurrence) -> List[Dict[str, Any]]:
        """The Sources of active Goals that the event belongs to and that subscribe to it."""
        from agno.company.execution import _call

        found: List[Dict[str, Any]] = []
        page = 1
        while True:
            rows, total = await _call(self.db, "get_sources", limit=_SOURCE_PAGE, page=page)
            found += [
                row
                for row in rows
                if row["type"] == self.type
                and self.same_reference(row, occurrence.reference)
                and occurrence.kind in self.subscribed(row)
            ]
            if not rows or page * _SOURCE_PAGE >= total:
                return found
            page += 1

    async def _task(self, source: Dict[str, Any], occurrence: Occurrence) -> Optional[Dict[str, Any]]:
        from agno.company.execution import _call

        rows, _ = await _call(
            self.db,
            "get_tasks",
            goal_id=source["goal_id"],
            dedupe_key=self.identity(source, occurrence),
            include_deleted=True,
            limit=1,
        )
        return rows[0] if rows else None

    async def _routine(self, source: Dict[str, Any]) -> Optional[str]:
        """The Routine of the Source's Goal whose auto-accept policy names the Source, or None."""
        from agno.company.execution import _call

        page = 1
        while True:
            rows, total = await _call(self.schedule_db, "get_schedules", enabled=True, limit=_SOURCE_PAGE, page=page)
            for row in sorted(rows, key=lambda row: row["id"]):
                metadata = (row.get("payload") or {}).get("metadata") or {}
                named = (metadata.get("auto_accept") or {}).get("source_ids") or []
                if (
                    row.get("managed_by") == "company"
                    and metadata.get("goal_id") == source["goal_id"]
                    and source["id"] in named
                ):
                    return row["id"]
            if not rows or page * _SOURCE_PAGE >= total:
                return None
            page += 1

    async def _project(self, source: Dict[str, Any], routine_id: str) -> Optional[str]:
        """The Routine's Project for this Source, proposed on first use. None when it was archived.

        A policy accepts nothing in the Default Project, so the Tasks it is to accept need a Project.
        It takes the id a Project the Routine proposes under this name has, which is what lets the
        policy approve it.
        """
        import time

        from agno.company.execution import _call
        from agno.company.manager import _routine_project_id

        name = self.project_name(source)
        project_id = _routine_project_id(source["goal_id"], routine_id, name)
        project = await _call(self.db, "get_project", project_id, include_deleted=True)
        if project is None:
            project = await _call(
                self.db,
                "create_project",
                {
                    "id": project_id,
                    "name": name,
                    "outcome": None,
                    "target_date": None,
                    "goal_id": source["goal_id"],
                    "status": "proposed",
                    "user_id": source.get("user_id"),
                    "transitions": [],
                    "created_at": int(time.time()),
                    "updated_at": None,
                    "deleted_at": None,
                },
                reuse=True,
            )
        return None if project.get("deleted_at") is not None else project_id

    async def _propose(self, source: Dict[str, Any], occurrence: Occurrence) -> Dict[str, Any]:
        from agno.company.sources import aread_source

        refusal = self.refusal(source, occurrence)
        if refusal is not None:
            return {"action": "skipped", "reason": refusal}
        run_id = f"{self.type}:{occurrence.delivery_id}"
        self.remember(source, run_id, occurrence)
        evidence = await aread_source(source, run_id, links=[occurrence.link])
        # With no Routine whose policy names the Source, the Task waits in Backlog for a person.
        routine_id = await self._routine(source)
        project_id = await self._project(source, routine_id) if routine_id else None
        if project_id is None:
            routine_id = None
        task = await self._manage(
            "intake",
            source_id=source["id"],
            run_id=run_id,
            routine_id=routine_id,
            project_id=project_id,
            proposal={
                **self.proposal(occurrence),
                "proposal_key": occurrence.path,
                "evidence_links": [occurrence.link],
                "evidence_hashes": {occurrence.link: evidence[0]["content_hash"]},
            },
            origin=ORIGIN,
        )
        proposed = any(entry.get("run_id") == run_id for entry in task.get("evidence") or [])
        return {"action": "proposed" if proposed else "exists", "task_id": task["id"]}

    def _activity(self, current: Optional[str], occurrence: Occurrence) -> Optional[str]:
        """The activity file with this event added, or None when the delivery is already in it."""
        marker = f"<!-- {occurrence.delivery_id} -->"
        if current and marker in current:
            return None
        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        entry = f"- {when} · {occurrence.summary}"
        if occurrence.text:
            entry += "\n" + quoted(occurrence.text)
        entries = ["- " + part.rstrip("\n") for part in (current or "").split("\n- ")[1:]]
        kept = [*entries[-(_ACTIVITY_ENTRIES - 1) :], f"{entry}\n  {marker}"]
        return self.activity_header(occurrence) + "\n" + "\n".join(kept) + "\n"

    async def _record(self, task: Dict[str, Any], occurrence: Occurrence) -> bool:
        """Add the event to the Task's activity file and attach the file. False for a delivery already recorded."""
        from agno.fs.errors import VersionConflictError

        path = f"tasks/{task['id']}/{self.activity_file}"
        for _ in range(3):
            current = await self._file("read", path)
            content = self._activity(current.get("content"), occurrence)
            if content is None:
                return False
            try:
                await self._file("write", path, content, expected_version=current["version"])
                break
            except VersionConflictError:
                # Two deliveries for one item arrived together: read what the other wrote and add to it.
                continue
        else:
            raise RuntimeError(f"The activity of Task {task['id']} kept changing; deliver the event again")
        if current["version"] == 0:
            try:
                await self._manage("change_task_context", task["id"], add=[{"kind": "file", "ref": path}])
            except (ValueError, LookupError, PermissionError) as exc:
                # A finished Task keeps its context; the activity is still in its folder.
                log_debug(f"Activity not attached to Task {task['id']}: {exc}")
        return True

    def _closed_reason(self) -> str:
        """Starts the reason of a cancellation made here, so a resumed item returns only such a Task to Backlog."""
        return f"{self.type}: item closed"

    async def _apply(self, source: Dict[str, Any], occurrence: Occurrence) -> Dict[str, Any]:
        task = await self._task(source, occurrence)
        if task is None:
            if occurrence.kind in self.proposing:
                return await self._propose(source, occurrence)
            return {"action": "skipped", "reason": "no Task tracks this item"}
        result: Dict[str, Any] = {"action": "exists", "task_id": task["id"]}
        if task.get("deleted_at") is not None:
            return {**result, "action": "skipped", "reason": "the Task is archived"}
        resumes = occurrence.kind in self.reopening
        if occurrence.kind in self.proposing and not resumes:
            # The Task is what this event would have proposed.
            return result
        recorded = await self._record(task, occurrence)
        result["action"] = "recorded" if recorded else "exists"
        if occurrence.kind in self.closing and task["status"] == "backlog":
            # Nobody accepted the proposal, so there is no work of a person's to undo.
            moved = await self._manage(
                "transition_task",
                task_id=task["id"],
                target="cancelled",
                reason=f"{self._closed_reason()} by {occurrence.sender}",
                expected_status="backlog",
            )
            if moved is not None:
                result["action"] = "cancelled"
        elif resumes and task["status"] == "cancelled":
            history = task.get("transitions") or []
            if history and str(history[-1].get("reason") or "").startswith(self._closed_reason()):
                moved = await self._manage(
                    "transition_task",
                    task_id=task["id"],
                    target="backlog",
                    reason=f"{self.type}: item reopened by {occurrence.sender}",
                    expected_status="cancelled",
                )
                if moved is not None:
                    result["action"] = "reopened"
        return result

    async def ahandle(self, event: Any) -> Dict[str, Any]:
        """Apply one verified event to every Goal whose Source subscribes to it.

        Raises when a Goal's Task could not be written, so the interface can ask for the event again.
        A second delivery changes nothing that an earlier one already wrote.
        """
        occurrence = self.occurrence(event)
        if occurrence is None:
            return {"status": "ignored", "reason": "the event is about no item a Source tracks"}
        sources = await self._sources(occurrence)
        if not sources:
            reason = f"no Source subscribes to {occurrence.kind} on {occurrence.reference}"
            return {"status": "ignored", "reason": reason}
        results = []
        for source in sources:
            try:
                outcome = await self._apply(source, occurrence)
            except Exception as exc:
                log_warning(
                    f"{occurrence.kind} on {occurrence.reference} {occurrence.path} failed for "
                    f"Goal {source['goal_id']}: {exc}"
                )
                raise
            results.append({"goal_id": source["goal_id"], "source_id": source["id"], **outcome})
        return {"status": "handled", "event": occurrence.kind, "item": occurrence.path, "tasks": results}

    def handle(self, event: Any) -> Dict[str, Any]:
        """``ahandle`` for a caller with no running event loop and a synchronous database."""
        if isinstance(self.db, AsyncBaseDb):
            raise TypeError("Use ahandle with an asynchronous database")
        return asyncio.run(self.ahandle(event))
