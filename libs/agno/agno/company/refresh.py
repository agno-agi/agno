"""Refresh proposals and retention through Company and filesystem APIs."""

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple

from agno.company.execution import _call
from agno.company.playbook import _require_goal_scope
from agno.db.schemas.goals import goal_metadata
from agno.utils.string import hash_string_sha256


async def _records(manager: Any, method: str, **filters: Any):
    rows = []
    page = 1
    while True:
        batch, total = await _call(manager, method, limit=100, page=page, **filters)
        rows.extend(batch)
        if page * 100 >= total:
            return rows
        page += 1


def _generated_page(path: str, content: str) -> bool:
    return (path == "summary.md" and "<!-- Company summary snapshot:" in content) or (
        path.startswith("project-completion/") and content.startswith("<!-- Company completion proposal -->\n")
    )


def _completion_proposal(project: Dict[str, Any], tasks: List[Dict[str, Any]]) -> Tuple[str, str]:
    """Render the same server facts for Refresh and automatic acceptance."""
    path = "project-completion/" + hash_string_sha256(project["id"]) + ".md"
    content = (
        "<!-- Company completion proposal -->\n# Complete "
        + project["name"]
        + "\n\n"
        + "Proposed transition: Done. Every Task is terminal. A human must review and accept this proposal "
        + "through the Project transition API. Refresh has not changed the Project's status.\n\n"
        + "Project: "
        + project["id"]
        + "\n\n"
        + "\n".join(
            "- " + task["id"] + ": " + task["status"]
            for task in sorted(tasks, key=lambda task: task["id"])
            if task.get("deleted_at") is None
        )
        + "\n"
    )
    return path, content


async def arefresh_goal(manager: Any, goal_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Propose completion and archive old terminal work without accepting it."""
    goal = await _call(manager, "get", goal_id)
    if goal is None:
        raise LookupError("Goal not found")
    _require_goal_scope(goal)
    days = goal_metadata(goal.get("metadata"))["archive_window_days"]
    cutoff = int(time.time()) - days * 86400
    result: Dict[str, Any] = {
        "archive_window_days": days,
        "completion_proposals": [],
        "archived_projects": [],
        "archived_tasks": [],
        "deleted_pages": [],
    }
    # Snapshot paging before deleting prevents offset pagination from skipping work.
    for kind in ("project", "task"):
        records = await _records(manager, "list_" + kind + "s", goal_id=goal_id)
        for record in records:
            updated = record.get("updated_at")
            if (
                record["status"] not in {"done", "cancelled"}
                or (updated if updated is not None else record["created_at"]) >= cutoff
            ):
                continue
            # Recheck terminal state and age in the existing soft-delete statement.
            if await _call(manager, "archive_" + kind, record["id"], user_id=None, updated_before=cutoff):
                result["archived_" + kind + "s"].append(record["id"])

    from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID

    result["deleted_automation_runs"] = await _call(
        manager.schedule_db,
        "delete_schedule_runs",
        COMPANY_AUTOMATION_SCHEDULE_ID,
        before=int(time.time()) - manager.automation_history_retention_days * 86400,
    )
    wiki = await _call(manager, "get_wiki", goal_id)
    filesystem = wiki.backend.filesystem
    for page in await filesystem.alist():
        if page.updated_at is None or page.updated_at >= cutoff:
            continue
        current = await filesystem.aread_with_meta(page.path)
        if (
            current is not None
            and current.metadata.updated_at is not None
            and current.metadata.updated_at < cutoff
            and _generated_page(page.path, current.content)
        ):
            if page.path == "summary.md":
                from agno.company.summary import _aload_summary_state

                # Upgrade old reports before retention removes their only delivery receipts.
                await _aload_summary_state(manager.db, goal_id, current.content)
            if await filesystem.adelete(page.path, expected_version=current.metadata.version):
                result["deleted_pages"].append(page.path)

    projects = await _records(manager, "list_projects", goal_id=goal_id, status="active")
    for project in projects:
        tasks = await _records(manager, "list_tasks", project_id=project["id"], include_deleted=True)
        if not tasks or any(
            task["status"] not in {"done", "cancelled"} for task in tasks if task.get("deleted_at") is None
        ):
            continue
        path, content = _completion_proposal(project, tasks)
        existing = await filesystem.aread_with_meta(path)
        if existing is None or existing.content != content:
            await _call(
                manager,
                "write_wiki",
                goal_id=goal_id,
                path=path,
                content=content,
                expected_version=existing.metadata.version if existing else 0,
                user_id=user_id,
            )
        result["completion_proposals"].append({"project_id": project["id"], "name": project["name"], "path": path})
    # Withdraw stale proposals after new work arrives or the Project leaves Active.
    pending = {proposal["path"] for proposal in result["completion_proposals"]}
    for page in await filesystem.alist("project-completion"):
        if page.path in pending:
            continue
        current = await filesystem.aread_with_meta(page.path)
        if (
            current is not None
            and _generated_page(page.path, current.content)
            and await filesystem.adelete(page.path, expected_version=current.metadata.version)
        ):
            result["deleted_pages"].append(page.path)
    return result


async def adelete_archived(manager: Any, days: int) -> Dict[str, List[str]]:
    """Delete for good everything that has been archived longer than days.

    Goals go first: deleting one removes its Projects, Tasks, Sources and Routines.
    """
    from agno.db.base import AsyncBaseDb
    from agno.scheduler import ScheduleManager
    from agno.utils.log import log_warning

    cutoff = int(time.time()) - days * 86400
    deleted: Dict[str, List[str]] = {"goals": [], "projects": [], "tasks": [], "sources": [], "routines": []}
    for kind, list_method, delete_method in (
        ("goals", "list", "delete"),
        ("projects", "list_projects", "delete_project"),
        ("tasks", "list_tasks", "delete_task"),
        ("sources", "list_sources", "delete_source"),
    ):
        for record in await _records(manager, list_method, deleted_only=True):
            if record["deleted_at"] >= cutoff or record.get("status") == "in_progress":
                continue
            try:
                if await _call(manager, delete_method, record["id"]):
                    deleted[kind].append(record["id"])
            except (ValueError, PermissionError) as exc:
                log_warning(f"Archived {kind[:-1]} {record['id']!r} was not deleted: {exc}")

    schedules = ScheduleManager(manager.schedule_db)
    is_async = isinstance(manager.schedule_db, AsyncBaseDb)
    try:
        rows = await schedules.alist_all() if is_async else await asyncio.to_thread(schedules.list_all)
    except RuntimeError:
        # No schedules table yet: this company has never had a Routine.
        rows = []
    for schedule in rows:
        archived_at = ((schedule.payload or {}).get("metadata") or {}).get("deleted_at")
        if schedule.managed_by != "company" or archived_at is None or archived_at >= cutoff:
            continue
        # Deleting the schedule also deletes its run history.
        if is_async:
            await schedules.adelete(schedule.id)
        else:
            await asyncio.to_thread(schedules.delete, schedule.id)
        deleted["routines"].append(schedule.id)
    return deleted


def refresh_goal(manager: Any, goal_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
    """Run the same retention and proposal operations through a synchronous manager."""
    return asyncio.run(arefresh_goal(manager, goal_id, user_id))


def delete_archived(manager: Any, days: int) -> Dict[str, List[str]]:
    """Run the same cleanup through a synchronous manager."""
    return asyncio.run(adelete_archived(manager, days))
