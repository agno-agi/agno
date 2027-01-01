"""Company archive transactions shared by the SQL adapters.

The adapters resolve tables and own the transaction. Async adapters use
AsyncSession.run_sync, so these same statements execute through their async driver.
Archive provenance lives in the existing JSON transition history, leaving lifecycle
status intact. Only the last archive event may authorize a cascading restore.
"""

import time
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, func, literal, or_, select, union_all

from agno.db.schemas.company import validate_company_details
from agno.db.schemas.goals import (
    _UNSET_OBJECTIVE,
    GoalUnavailable,
    ObjectiveChanged,
    same_text,
)
from agno.db.schemas.projects import is_default_project, refuse_default_project
from agno.db.schemas.sources import source_record
from agno.db.schemas.tasks import (
    MOVABLE_TASK_STATUSES,
    OPEN_TASK_STATUSES,
    TASK_MOVE_REFUSAL,
    CancelledProjectError,
    OpenTaskLimitError,
    task_context_after,
)


def _active_parent(parent: Any, parent_id: Any) -> Any:
    return select(parent.c.id).where(parent.c.id == parent_id, parent.c.deleted_at.is_(None)).exists()


def active_parents(stmt: Any, table: Any, goals: Any, projects: Any = None) -> Any:
    """Hide children of archived parents before counting or paging. A record with no Goal has none to hide it."""
    stmt = stmt.where(or_(table.c.goal_id.is_(None), _active_parent(goals, table.c.goal_id)))
    if projects is not None:
        stmt = stmt.where(or_(table.c.project_id.is_(None), _active_parent(projects, table.c.project_id)))
    return stmt


def lock_goal(sess: Any, goals: Any, goal_id: str) -> None:
    """Serialize hierarchy writes on the Goal, including on SQLite.

    A no-op UPDATE obtains a write lock without changing the activity timestamp.
    Every child creation, move, transition and restore shares this lock with archive.
    """
    stmt = goals.update().where(goals.c.id == goal_id, goals.c.deleted_at.is_(None))
    row = sess.execute(stmt.values(updated_at=goals.c.updated_at).returning(goals.c.id)).first()
    if row is None:
        raise GoalUnavailable("Goal is missing or archived")


def lock_parent(sess: Any, goals: Any, projects: Any, goal_id: Optional[str], project_id: Optional[str] = None) -> None:
    """Serialize a hierarchy write on the record's Goal, or on its Project when the record has no Goal.

    A Project and its Tasks with no Goal share the Project's row as their lock, the way records
    of a Goal share the Goal's row. A new Project with no Goal has nothing to wait for.
    """
    if goal_id is not None:
        lock_goal(sess, goals, goal_id)
    elif project_id is not None:
        sess.execute(projects.update().where(projects.c.id == project_id).values(updated_at=projects.c.updated_at))


def lock_adopted_goal(sess: Any, goals: Any, locked_goal_id: Optional[str], goal_id: Optional[str]) -> None:
    """Lock the Goal a Task took in a move that finished while this write waited for its lock.

    The write locked the parent the Task had when it was first read. A Task with no Goal can take
    its new Project's Goal in between, and from then on its writes are serialized on that Goal.
    """
    if goal_id is not None and goal_id != locked_goal_id:
        lock_goal(sess, goals, goal_id)


def require_open_room(sess: Any, tasks: Any, task_id: str, auto_accept: Dict[str, Any]) -> None:
    """Refuse an automatic acceptance when its Routine already has max_open Tasks open.

    The caller holds the Goal lock, so two acceptances cannot both count a free place.
    A receipt with no max_open is not counted.
    """
    limit = auto_accept.get("max_open")
    if limit is None:
        return
    open_now = sess.execute(
        select(func.count())
        .select_from(tasks)
        .where(
            tasks.c.routine_id == auto_accept["routine_id"],
            tasks.c.id != task_id,
            tasks.c.status.in_(OPEN_TASK_STATUSES),
            tasks.c.deleted_at.is_(None),
        )
    ).scalar()
    if (open_now or 0) >= limit:
        raise OpenTaskLimitError(
            f"Routine has {open_now} Tasks open, its limit. Complete or cancel one for it to accept more"
        )


def require_project(
    sess: Any,
    projects: Any,
    project_id: Optional[str],
    goal_id: Optional[str],
    task_status: Optional[str] = None,
    *,
    reject_proposed: bool = False,
    reject_cancelled: bool = False,
) -> None:
    if project_id is None:
        return
    if goal_id is None:
        # No Goal row serializes this write with the Project's own transitions, so the Project is
        # locked before it is read. A move then cannot land in a Project that completes meanwhile.
        lock_parent(sess, None, projects, None, project_id)
    row = sess.execute(select(projects).where(projects.c.id == project_id)).first()
    if row is None or row._mapping["deleted_at"] is not None:
        raise ValueError("Project is missing or archived")
    # A Task carries its Project's Goal, or none when the Project has none. The Default Project
    # holds Tasks of any Goal and of none.
    if not is_default_project(project_id) and row._mapping["goal_id"] != goal_id:
        raise ValueError("Task and Project must belong to the same Goal")
    if reject_cancelled and row._mapping["status"] == "cancelled":
        raise CancelledProjectError("Cannot change Task status in a cancelled Project")
    if reject_proposed and row._mapping["status"] == "proposed":
        raise ValueError("Project approval is required before creating Tasks outside Backlog or moving them to Ready")
    if (
        task_status is not None
        and task_status not in {"done", "cancelled"}
        and row._mapping["status"] in {"done", "cancelled"}
    ):
        raise ValueError("Cannot add open work to a completed or cancelled Project")


def require_move(
    sess: Any,
    goals: Any,
    projects: Any,
    task: Any,
    project_id: str,
    moved_by: Optional[str] = None,
    goal_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Check a Task's move into a Project, and return the fields the move also changes.

    task is the stored row's goal_id, status, project_id and transitions. A Task with no Goal that
    moves into a Project with a Goal takes that Goal, and one that moves into or stays in the
    Default Project takes goal_id when it is given. The Goal is locked first, as for every write
    under it. A Task that has a Goal keeps it, so its Project must have the same one or be the
    Default Project. A Backlog draft may sit in a proposed Project; an accepted Task moves only
    into an active one, and not while a policy's acceptance holds it Ready, because the policy
    accepted it for the Project it was in. A move that changes the Project, or files the Task under
    a Goal where it is, is added to the Task's history with who made it, and with the Goal when the
    Task took one in the Default Project.
    """
    task_goal_id, status = task["goal_id"], task["status"]
    changed: Dict[str, Any] = {}
    if status not in MOVABLE_TASK_STATUSES:
        # The update that follows matches no row in this stage, as for any other frozen field.
        return changed
    if task_goal_id is None and not is_default_project(project_id):
        goal_id = sess.execute(select(projects.c.goal_id).where(projects.c.id == project_id)).scalar()
        if goal_id is not None:
            lock_goal(sess, goals, goal_id)
            changed = {"goal_id": goal_id}
    elif task_goal_id is None and goal_id is not None:
        lock_goal(sess, goals, goal_id)
        changed = {"goal_id": goal_id}
    require_project(sess, projects, project_id, changed.get("goal_id", task_goal_id), "backlog")
    filed = project_id == task["project_id"] and "goal_id" in changed
    if project_id == task["project_id"] and not filed:
        return changed
    # A Project names its own Goal. The Default Project holds Tasks of any Goal, so the Goal a Task
    # takes there is written on the entry, whether or not the Task also changed Project.
    took_goal = "goal_id" in changed and (filed or is_default_project(project_id))
    history = task["transitions"] or []
    if status != "backlog":
        target = sess.execute(select(projects.c.status).where(projects.c.id == project_id)).scalar()
        if target != "active":
            raise ValueError(TASK_MOVE_REFUSAL["inactive"])
        acceptances = [entry for entry in history if entry.get("target") == "ready" and not entry.get("action")]
        if status == "ready" and acceptances and acceptances[-1].get("auto_accept"):
            raise ValueError(TASK_MOVE_REFUSAL["policy"])
    changed["transitions"] = [
        *history,
        {
            "action": "move",
            "reason": "Filed under a Goal" if filed else "Moved to another Project",
            "project": {"from": task["project_id"], "to": project_id},
            **({"goal": {"from": None, "to": changed["goal_id"]}} if took_goal else {}),
            "created_at": int(time.time()),
            "user_id": moved_by,
        },
    ]
    return changed


def needs_input_filter(tasks: Any, wanted: bool) -> Any:
    """Select the same pending questions as task_needs_input before counting or paging."""
    from sqlalchemy import cast
    from sqlalchemy.dialects.postgresql import JSONB, JSONPATH

    from agno.db.schemas.tasks import NEEDS_INPUT_KEY

    # An answer closes the question until another attempt starts. Ordinary board moves
    # leave both the result and the answer in place.
    if isinstance(tasks.c.transitions.type, JSONB):
        attempts_and_answers = cast("$[*] ? (exists(@.attempt) || exists(@.answers))", JSONPATH)
        events = func.jsonb_path_query_array(tasks.c.transitions, attempts_and_answers, type_=JSONB)
        last_answer = events[-1]["answers"]["attempt"].as_integer()
    else:
        steps = func.json_each(tasks.c.transitions).table_valued("key", "value")
        answer = func.json_extract(steps.c.value, "$.answers.attempt")
        last_answer = (
            select(answer)
            .where(or_(answer.is_not(None), func.json_extract(steps.c.value, "$.attempt").is_not(None)))
            .order_by(steps.c.key.desc())
            .limit(1)
            .correlate(tasks)
            .scalar_subquery()
        )
    question = tasks.c.result[NEEDS_INPUT_KEY].as_string()
    pending = and_(tasks.c.status == "in_review", question.is_not(None), last_answer.is_(None))
    return pending if wanted else ~pending


def existing_task_proposal(
    sess: Any, tasks: Any, data: Dict[str, Any], proposal_source: Optional[Dict[str, Any]] = None
) -> Optional[Dict[str, Any]]:
    """A completed proposal remains idempotent even after its Project is completed."""
    if data.get("dedupe_key") is None:
        return None
    row = sess.execute(
        select(tasks)
        .where(tasks.c.goal_id == data["goal_id"], tasks.c.dedupe_key == data["dedupe_key"])
        .with_for_update()
    ).first()
    if row is None:
        return None
    task = dict(row._mapping)
    if proposal_source is None or task["status"] != "backlog" or task.get("deleted_at") is not None:
        return task

    # A new reader revision changes the observation hash even when every cited document is unchanged.
    # Keep the proposal's evidence intact and record which current hashes verify those same documents.
    observation = data.get("metadata") or {}
    current_hashes = observation.get("document_hashes") or {}
    # Direct-link reads retain their content hashes, but only a matching new observation can renew evidence.
    if not current_hashes or observation.get("outside_source_filters"):
        return task
    metadata = task.get("metadata") or {}
    original_hashes = metadata.get("document_hashes") or {}
    original = task.get("evidence") or []
    observed = {(item["source_id"], item["link"]): item for item in data.get("evidence") or []}
    if not original or len(original) != len(observed):
        return task
    verified = {}
    for item in original:
        if not isinstance(item, dict):
            return task
        current = observed.get((item.get("source_id"), item.get("link")))
        original_hash = item.get("content_hash")
        if not current or not isinstance(original_hash, str):
            return task
        # Before the first edit, the observation hash was already the hash of the document alone.
        if current_hashes.get(current["content_hash"]) != original_hashes.get(original_hash, original_hash):
            return task
        if current["content_hash"] != original_hash:
            verified[original_hash] = current["content_hash"]
    if not verified or verified == metadata.get("revalidated_hashes"):
        return task
    updated = (
        tasks.update()
        .where(tasks.c.id == task["id"])
        .values(metadata={**metadata, "revalidated_hashes": verified}, updated_at=int(time.time()))
    )
    return dict(sess.execute(updated.returning(tasks)).mappings().one())


def lock_child(
    sess: Any,
    goals: Any,
    projects: Any,
    table: Any,
    record_id: str,
    restoring: bool = False,
    reject_cancelled: bool = False,
    moving_to: Optional[str] = None,
) -> None:
    """Restoring checks the record's own status, so hidden open work cannot re-enter a terminal Project.

    moving_to is the Project a Task is being moved into. A Task with no Goal locks its Project's
    row, so a move between two Projects with no Goal locks both, lower id first: two opposite moves
    then wait for each other instead of deadlocking. A Project that has a Goal is protected by its
    Goal's lock, which the move takes afterwards, so its row is not locked here: a write to that
    Project holds the Goal and then writes the row, and the two would wait on each other.
    """
    row = sess.execute(select(table).where(table.c.id == record_id)).first()
    if row is None:
        return
    record = row._mapping
    own_project = record["project_id"] if "project_id" in table.c else record_id
    both_rows = record["goal_id"] is None and bool(moving_to) and bool(own_project) and moving_to != own_project
    if both_rows:
        # A Project's Goal never changes, so it is read before any lock is held.
        target_goal = sess.execute(select(projects.c.goal_id).where(projects.c.id == moving_to)).scalar()
        both_rows = target_goal is None
    if both_rows:
        for project_id in sorted((str(own_project), str(moving_to))):
            lock_parent(sess, goals, projects, None, project_id)
    else:
        lock_parent(sess, goals, projects, record["goal_id"], own_project)
    # Read the Task again after taking the lock: a move may have won it, and given the Task a Goal.
    if "project_id" in table.c:
        row = sess.execute(select(table).where(table.c.id == record_id)).one()
        lock_adopted_goal(sess, goals, record["goal_id"], row._mapping["goal_id"])
        status = row._mapping["status"] if restoring else None
        require_project(
            sess,
            projects,
            row._mapping["project_id"],
            row._mapping["goal_id"],
            status,
            reject_cancelled=reject_cancelled,
        )


def checked_task_transition(row: Any, expected_revision: Optional[str]) -> Optional[Dict[str, Any]]:
    """Check the row returned by UPDATE inside the transaction. Raising rolls back a raced edit."""
    from agno.db.schemas.tasks import task_revision

    if row is None:
        return None
    task = dict(row._mapping)
    if expected_revision is not None and task_revision(task) != expected_revision:
        raise ValueError("The Task changed while it was being accepted. Show it again before approval.")
    return task


def change_task_context(
    sess: Any,
    goals: Any,
    projects: Any,
    tasks: Any,
    task_id: str,
    add: Optional[List[Dict[str, Any]]],
    remove: Optional[List[str]],
    expected_status: Optional[str],
) -> Optional[Dict[str, Any]]:
    """Change a Task's context list under the lock its other writes take, so two changes never lose one."""
    lock_child(sess, goals, projects, tasks, task_id)
    # The row lock covers a Task that has neither a Goal nor a Project to lock on.
    found = select(tasks).where(tasks.c.id == task_id, tasks.c.deleted_at.is_(None)).with_for_update()
    row = sess.execute(found).first()
    if row is None or (expected_status is not None and row._mapping["status"] != expected_status):
        return None
    context = task_context_after(dict(row._mapping), add, remove)
    if context == (row._mapping["context"] or []):
        # Nothing changed, so the Task keeps its updated_at and a decision made on that version still applies.
        return dict(row._mapping)
    stmt = tasks.update().where(tasks.c.id == task_id).values(context=context, updated_at=int(time.time()))
    return dict(sess.execute(stmt.returning(tasks)).one()._mapping)


def open_project_tasks(tasks: Any, project_id: str) -> Any:
    """Visible non-terminal Tasks keep a Project from finishing or retiring; archived ones are hidden everywhere."""
    return select(tasks).where(
        tasks.c.project_id == project_id,
        tasks.c.deleted_at.is_(None),
        tasks.c.status.not_in(["done", "cancelled"]),
    )


def _event(record: Dict[str, Any], action: str, now: int, parent: Optional[Dict[str, str]] = None) -> Any:
    return [
        *(record.get("transitions") or []),
        {
            "action": action,
            "from": record["status"],
            "target": record["status"],
            "reason": "Parent archived" if parent else ("Archived" if action == "archive" else "Restored"),
            "created_at": now,
            "user_id": None,
            "archived_by": parent,
        },
    ]


def task_restore_fields(record: Dict[str, Any]) -> Dict[str, Any]:
    """Close a cascade event without changing standalone Task acceptance history.

    Ordinary Task archive only changes deleted_at. Its restore must also leave
    lifecycle history intact because queued execution fences against that history.
    """
    now = int(time.time())
    fields: Dict[str, Any] = {"deleted_at": None, "updated_at": now}
    history = record.get("transitions") or []
    if history and history[-1].get("action") == "archive":
        fields["transitions"] = _event(record, "restore", now)
    return fields


def _archive_children(sess: Any, table: Any, condition: Any, parent: Dict[str, str], now: int) -> None:
    rows = sess.execute(select(table).where(condition, table.c.deleted_at.is_(None))).mappings().all()
    for row in rows:
        sess.execute(
            table.update()
            .where(table.c.id == row["id"])
            .values(deleted_at=now, updated_at=now, transitions=_event(dict(row), "archive", now, parent))
        )


def _restore_children(sess: Any, table: Any, condition: Any, parent: Dict[str, str], now: int) -> None:
    rows = sess.execute(select(table).where(condition, table.c.deleted_at.is_not(None))).mappings().all()
    for row in rows:
        history = row["transitions"] or []
        if not history or history[-1].get("action") != "archive" or history[-1].get("archived_by") != parent:
            continue
        sess.execute(
            table.update()
            .where(table.c.id == row["id"])
            .values(deleted_at=None, updated_at=now, transitions=_event(dict(row), "restore", now))
        )


def _refuse_open_tasks(sess: Any, tasks: Any, condition: Any) -> None:
    # Archived Tasks are hidden from lists and counts, so they must not block either.
    rows = (
        sess.execute(
            select(tasks.c.id, tasks.c.title)
            .where(
                condition,
                tasks.c.deleted_at.is_(None),
                tasks.c.status.in_(["ready", "in_progress", "in_review"]),
            )
            .order_by(tasks.c.id)
        )
        .mappings()
        .all()
    )
    if rows:
        raise ValueError({"message": "Cannot archive with active Tasks", "tasks": [dict(row) for row in rows]})


def deleted_filter(stmt: Any, table: Any, include_deleted: bool, deleted_only: bool = False) -> Any:
    """Hide archived records unless they are asked for; deleted_only lists only the archived ones."""
    if deleted_only:
        return stmt.where(table.c.deleted_at.is_not(None))
    return stmt if include_deleted else stmt.where(table.c.deleted_at.is_(None))


def permanently_delete_record(sess: Any, tables: Dict[str, Any], kind: str, record_id: str) -> bool:
    """Remove an archived Goal, Project, Task or Source for good, with the records inside it.

    Only an archived record is removed. The caller archives first, so the archive checks apply.
    """
    table = tables[kind + "s"]
    archived = select(table.c.id).where(table.c.id == record_id, table.c.deleted_at.is_not(None))
    if sess.execute(archived).first() is None:
        return False
    children = {"goal": ["tasks", "projects", "sources", "findings"], "project": ["tasks"]}.get(kind, [])
    for name in children:
        child = tables.get(name)
        if child is not None:
            sess.execute(child.delete().where(child.c[kind + "_id"] == record_id))
    sess.execute(table.delete().where(table.c.id == record_id))
    return True


def archive_goal(
    sess: Any, goals: Any, projects: Any, tasks: Any, goal_id: str, user_id: Optional[str], schedule_db: Any
) -> bool:
    from agno.db.sql.goal_routines import archive_goal_schedules

    stmt = goals.update().where(goals.c.id == goal_id, goals.c.deleted_at.is_(None))
    if user_id is not None:
        stmt = stmt.where(goals.c.user_id == user_id)
    now = int(time.time())
    # Lock and change the parent first; a refusal rolls back the whole transaction.
    row = sess.execute(stmt.values(deleted_at=now, updated_at=now).returning(goals.c.metadata)).first()
    if row is None:
        return False
    _refuse_open_tasks(sess, tasks, tasks.c.goal_id == goal_id)
    if schedule_db is not None:
        archive_goal_schedules(sess.connection(), schedule_db, goal_id)
    metadata = dict(row[0] or {})
    if "routine_ids" in metadata:
        sess.execute(goals.update().where(goals.c.id == goal_id).values(metadata={**metadata, "routine_ids": []}))
    parent = {"type": "goal", "id": goal_id}
    _archive_children(sess, projects, projects.c.goal_id == goal_id, parent, now)
    _archive_children(sess, tasks, tasks.c.goal_id == goal_id, parent, now)
    return True


def restore_goal(
    sess: Any, goals: Any, projects: Any, tasks: Any, goal_id: str, user_id: Optional[str]
) -> Optional[Dict[str, Any]]:
    stmt = goals.update().where(goals.c.id == goal_id, goals.c.deleted_at.is_not(None))
    if user_id is not None:
        stmt = stmt.where(goals.c.user_id == user_id)
    now = int(time.time())
    row = sess.execute(stmt.values(deleted_at=None, updated_at=now).returning(goals)).first()
    if row is None:
        return None
    parent = {"type": "goal", "id": goal_id}
    _restore_children(sess, projects, projects.c.goal_id == goal_id, parent, now)
    _restore_children(sess, tasks, tasks.c.goal_id == goal_id, parent, now)
    return dict(row._mapping)


def archive_project(
    sess: Any,
    goals: Any,
    projects: Any,
    tasks: Any,
    project_id: str,
    user_id: Optional[str],
    updated_before: Optional[int] = None,
) -> bool:
    refuse_default_project(project_id, "archive")
    lock_child(sess, goals, projects, projects, project_id)
    stmt = select(projects).where(projects.c.id == project_id, projects.c.deleted_at.is_(None))
    if user_id is not None:
        stmt = stmt.where(projects.c.user_id == user_id)
    if updated_before is not None:
        stmt = stmt.where(
            projects.c.status.in_(["done", "cancelled"]),
            func.coalesce(projects.c.updated_at, projects.c.created_at) < updated_before,
        )
    row = sess.execute(stmt).first()
    if row is None:
        return False
    _refuse_open_tasks(sess, tasks, tasks.c.project_id == project_id)
    if updated_before is not None and sess.execute(open_project_tasks(tasks, project_id)).first() is not None:
        return False
    now = int(time.time())
    sess.execute(
        projects.update()
        .where(projects.c.id == project_id)
        .values(deleted_at=now, updated_at=now, transitions=_event(dict(row._mapping), "archive", now))
    )
    _archive_children(sess, tasks, tasks.c.project_id == project_id, {"type": "project", "id": project_id}, now)
    return True


def restore_project(
    sess: Any, goals: Any, projects: Any, tasks: Any, project_id: str, user_id: Optional[str]
) -> Optional[Dict[str, Any]]:
    lock_child(sess, goals, projects, projects, project_id)
    stmt = select(projects).where(projects.c.id == project_id, projects.c.deleted_at.is_not(None))
    if user_id is not None:
        stmt = stmt.where(projects.c.user_id == user_id)
    row = sess.execute(stmt).first()
    if row is None:
        return None
    now = int(time.time())
    restored = sess.execute(
        projects.update()
        .where(projects.c.id == project_id)
        .values(deleted_at=None, updated_at=now, transitions=_event(dict(row._mapping), "restore", now))
        .returning(projects)
    ).one()
    _restore_children(sess, tasks, tasks.c.project_id == project_id, {"type": "project", "id": project_id}, now)
    return dict(restored._mapping)


def goal_counts(
    sess: Any,
    goals: Any,
    projects: Any,
    tasks: Any,
    sources: Optional[Any],
    findings: Optional[Any],
    goal_ids: List[str],
) -> Dict[str, Dict[str, Any]]:
    """One grouped SQL statement for every kind of child on a Goal page."""
    from agno.db.schemas.tasks import TASK_TRANSITIONS

    counts: Dict[str, Dict[str, Any]] = {
        pid: {"projects": 0, "sources": 0, "findings": 0, "tasks": dict.fromkeys(TASK_TRANSITIONS, 0)}
        for pid in goal_ids
    }
    if not goal_ids:
        return counts
    # Check the grouped parent once per group. The other parent can vary between Tasks
    # in the same group, so its archive filter must run before counting.
    project_query = (
        select(projects.c.goal_id.label("parent_id"), literal("projects").label("kind"), func.count().label("total"))
        .where(
            projects.c.goal_id.in_(goal_ids),
            projects.c.deleted_at.is_(None),
            projects.c.status.in_(["proposed", "active"]),
        )
        .group_by(projects.c.goal_id)
        .having(_active_parent(goals, projects.c.goal_id))
    )
    task_query = (
        select(tasks.c.goal_id.label("parent_id"), tasks.c.status.label("kind"), func.count().label("total"))
        .where(
            tasks.c.goal_id.in_(goal_ids),
            tasks.c.deleted_at.is_(None),
            or_(tasks.c.project_id.is_(None), _active_parent(projects, tasks.c.project_id)),
        )
        .group_by(tasks.c.goal_id, tasks.c.status)
        .having(_active_parent(goals, tasks.c.goal_id))
    )
    queries = [project_query, task_query]
    if sources is not None:
        queries.append(
            select(sources.c.goal_id.label("parent_id"), literal("sources").label("kind"), func.count().label("total"))
            .where(sources.c.goal_id.in_(goal_ids), sources.c.deleted_at.is_(None))
            .group_by(sources.c.goal_id)
            .having(_active_parent(goals, sources.c.goal_id))
        )
    if findings is not None:
        # Slack delivery clears the Inbox. The Goal tab counts a Finding until acknowledgement.
        queries.append(
            select(
                findings.c.goal_id.label("parent_id"),
                literal("findings").label("kind"),
                func.count().label("total"),
            )
            .where(findings.c.goal_id.in_(goal_ids), findings.c.acknowledged_at.is_(None))
            .group_by(findings.c.goal_id)
            .having(_active_parent(goals, findings.c.goal_id))
        )
    for row in sess.execute(union_all(*queries)).mappings():
        if row["kind"] in ("projects", "sources", "findings"):
            counts[row["parent_id"]][row["kind"]] = row["total"]
        else:
            counts[row["parent_id"]]["tasks"][row["kind"]] = row["total"]
    return counts


def project_counts(
    sess: Any, goals: Any, projects: Any, tasks: Any, project_ids: List[str]
) -> Dict[str, Dict[str, Any]]:
    """One grouped SQL statement for all Task statuses on a Project page."""
    from agno.db.schemas.tasks import TASK_TRANSITIONS

    counts: Dict[str, Dict[str, Any]] = {pid: {"tasks": dict.fromkeys(TASK_TRANSITIONS, 0)} for pid in project_ids}
    if not project_ids:
        return counts
    query = (
        select(tasks.c.project_id, tasks.c.status, func.count().label("total"))
        .where(
            tasks.c.project_id.in_(project_ids),
            tasks.c.deleted_at.is_(None),
            or_(tasks.c.goal_id.is_(None), _active_parent(goals, tasks.c.goal_id)),
        )
        .group_by(tasks.c.project_id, tasks.c.status)
        .having(_active_parent(projects, tasks.c.project_id))
    )
    for row in sess.execute(query).mappings():
        counts[row["project_id"]]["tasks"][row["status"]] = row["total"]
    return counts


def create_company_source(
    sess: Any, goals: Any, table: Any, source_data: Dict[str, Any], reuse: bool
) -> Dict[str, Any]:
    """Serialize Source additions with Goal archives and identical discoveries."""
    lock_goal(sess, goals, source_data["goal_id"])
    if reuse:
        existing = _matching_source(sess, table, source_data)
        if existing is not None:
            return source_record(existing)
    return source_record(sess.execute(table.insert().values(**source_data).returning(table)).one()._mapping)


def record_sqlite_source_read(connection, goals, table, source, read_at):
    """Keep SQLite's short busy timeout through commit, which can also wait for readers."""
    from sqlalchemy.orm import Session

    if read_at <= (source.get("last_read_at") or 0):
        return
    timeout = None
    try:
        with Session(bind=connection) as sess, sess.begin():
            timeout = sess.connection().exec_driver_sql("PRAGMA busy_timeout").scalar_one()
            if timeout > 100:
                connection.exec_driver_sql("PRAGMA busy_timeout = 100")
            record_source_read(sess, goals, table, source, read_at)
    finally:
        # The adapter holds this connection until its original timeout is restored.
        if timeout is not None and timeout > 100 and not connection.invalidated:
            connection.exec_driver_sql(f"PRAGMA busy_timeout = {int(timeout)}")


def record_source_read(sess, goals, table, source, read_at):
    """Record a successful read only if the same reader is still active."""
    if read_at <= (source.get("last_read_at") or 0):
        return
    if sess.get_bind().dialect.name == "postgresql":
        # Readers of different Sources can share the Goal lock. An archive still has to wait.
        sess.connection().exec_driver_sql("SET LOCAL lock_timeout = '100ms'")
        goal = select(goals.c.id).where(goals.c.id == source["goal_id"], goals.c.deleted_at.is_(None))
        if sess.execute(goal.with_for_update(read=True)).first() is None:
            return
    else:
        try:
            lock_goal(sess, goals, source["goal_id"])
        except GoalUnavailable:
            return
    active = (table.c.id == source["id"], table.c.deleted_at.is_(None))
    row = sess.execute(select(table).where(*active).with_for_update()).mappings().first()
    if row is None:
        return
    current = source_record(row)
    if read_at <= (current["last_read_at"] or 0) or any(
        current[k] != source[k] for k in ("goal_id", "type", "reference", "credential_ref", "config")
    ):
        return
    config = dict(current["config"] or {})
    config["metadata"] = {**(config.get("metadata") or {}), "last_read_at": read_at}
    if current["config"] is None:
        config["metadata"]["null_config"] = True
    sess.execute(table.update().where(*active).values(config=config))


def _matching_source(sess, table, source_data, exclude=None):
    peers = select(table).where(table.c.goal_id == source_data["goal_id"])
    if exclude is not None:
        peers = peers.where(table.c.id != exclude)
    identity = None
    if source_data["type"] == "slack":
        from agno.company.slack_source import same_slack_source, slack_channel_identity

        identity = slack_channel_identity(source_data.get("config"))
    if identity is not None:
        # A Slack channel is its workspace and channel ID: a name can change, and can pass to another channel.
        rows = sess.execute(peers.where(table.c.type == "slack")).all()
        for row in rows:
            existing = dict(row._mapping)
            if slack_channel_identity(existing.get("config")) == identity:
                return same_slack_source(existing, source_data["reference"], source_data.get("config") or {})
    else:
        same_reference = table.c.reference == source_data["reference"]
        if source_data["type"] == "github":
            # GitHub reads a repository's name in any case.
            same_reference = func.lower(table.c.reference) == source_data["reference"].lower()
        rows = sess.execute(peers.where(same_reference)).all()
        for row in rows:
            existing = dict(row._mapping)
            config = {key: value for key, value in (existing.get("config") or {}).items() if key != "metadata"}
            requested = {key: value for key, value in (source_data.get("config") or {}).items() if key != "metadata"}
            if existing["type"] == source_data["type"] == "github":
                from agno.company.github_source import filters

                # The same filters written two ways, such as {} and {"days": 7}, are one Source.
                config, requested = filters(config), filters(requested)
            if (
                existing.get("deleted_at") is not None
                or existing["type"] != source_data["type"]
                or existing.get("credential_ref") != source_data.get("credential_ref")
                or config != requested
            ):
                raise ValueError(
                    "Source "
                    + existing["id"]
                    + " already uses this reference with conflicting configuration or is archived"
                )
        if rows:
            return dict(rows[0]._mapping)
    return None


def edit_company_source(sess, goals, table, original, reference, config, binding):
    from agno.db.schemas.sources import SourceChanged

    lock_goal(sess, goals, original["goal_id"])
    stmt = select(table).where(table.c.id == original["id"], table.c.deleted_at.is_(None)).with_for_update()
    row = sess.execute(stmt).mappings().first()
    if row is None:
        raise LookupError("Source not found")
    row = source_record(row)
    if reference == row["reference"] and config == row["config"]:
        return row
    if any(row[key] != original[key] for key in ("type", "reference", "config", "credential_ref")):
        raise SourceChanged("The Source changed. Reload it before editing.")
    # Old deployments may already have two readers for a channel. Binding their original
    # channel IDs on first read preserves their evidence and lets them continue to deduplicate Tasks.
    if row["type"] == "slack" and not binding:
        candidate = {**row, "reference": reference, "config": config}
        try:
            duplicate = _matching_source(sess, table, candidate, exclude=row["id"])
        except ValueError as exc:
            raise SourceChanged(str(exc)) from exc
        if duplicate is not None:
            raise SourceChanged(f"Source {duplicate['id']} already uses this reference")
    changed = (
        table.update()
        .where(table.c.id == row["id"])
        .values(reference=reference, config=config, updated_at=int(time.time()))
    )
    return source_record(sess.execute(changed.returning(table)).mappings().one())


def require_proposal_source(sess, table, goal_id, source):
    """The Goal lock serializes the insertion with edits after the reader returned."""
    from agno.db.schemas.sources import source_revision

    row = (
        sess.execute(
            select(table).where(table.c.id == source["id"], table.c.goal_id == goal_id, table.c.deleted_at.is_(None))
        )
        .mappings()
        .first()
        if table is not None
        else None
    )
    if row is None or source_revision(dict(row)) != source_revision(source) or row["reference"] != source["reference"]:
        raise ValueError("Proposal evidence changed; read the Source again before proposing work")


def link_goal_routine(sess: Any, goals: Any, goal_id: str, schedule_id: str) -> Dict[str, Any]:
    """Serialize metadata appends without comparing database-specific JSON encodings."""
    from agno.db.schemas.goals import goal_metadata

    lock_goal(sess, goals, goal_id)
    row = sess.execute(select(goals).where(goals.c.id == goal_id)).one()
    metadata = goal_metadata(dict(row._mapping["metadata"] or {}))
    ids = list(metadata.get("routine_ids") or [])
    if schedule_id not in ids:
        metadata["routine_ids"] = [*ids, schedule_id]
        row = sess.execute(
            goals.update()
            .where(goals.c.id == goal_id)
            .values(metadata=metadata, updated_at=int(time.time()))
            .returning(goals)
        ).one()
    return dict(row._mapping)


def update_goal_row(
    sess: Any,
    goals: Any,
    goal_id: str,
    user_id: Optional[str],
    fields: Dict[str, Any],
    expected_objective: Optional[str] = _UNSET_OBJECTIVE,
) -> Optional[Dict[str, Any]]:
    """Update an active Goal; replacing metadata keeps the Routine ids linked to it.

    With expected_objective the Goal is written only while it still holds that text, spacing aside.
    Two such updates of one Goal run one after the other, so the second compares with what the
    first wrote. Raises ObjectiveChanged when the Goal holds another text.
    """
    stmt = goals.update().where(goals.c.id == goal_id, goals.c.deleted_at.is_(None))
    if user_id is not None:
        stmt = stmt.where(goals.c.user_id == user_id)
    if expected_objective is not _UNSET_OBJECTIVE:
        # A no-op UPDATE takes the write lock, as lock_goal does, and returns the objective as it is
        # under that lock. The lock is held until the transaction ends.
        row = sess.execute(stmt.values(updated_at=goals.c.updated_at).returning(goals.c.objective)).first()
        if row is None:
            return None
        if not same_text(expected_objective, row[0]):
            raise ObjectiveChanged(row[0])
    if "metadata" in fields and "routine_ids" not in fields["metadata"]:
        # A no-op UPDATE takes the write lock link_goal_routine uses before reading the links.
        row = sess.execute(stmt.values(updated_at=goals.c.updated_at).returning(goals.c.metadata)).first()
        if row is None:
            return None
        routine_ids = (row[0] or {}).get("routine_ids")
        if routine_ids:
            fields = {**fields, "metadata": {**fields["metadata"], "routine_ids": routine_ids}}
    result = sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(goals)).fetchone()
    return dict(result._mapping) if result else None


def insert_company_if_missing(conn: Any, table: Any, name: str, description: Optional[str]) -> None:
    """Claim the singleton on the caller's transaction without changing an existing row."""
    validate_company_details({"name": name, "description": description})
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    now = int(time.time())
    conn.execute(
        insert(table)
        .values(id="company", name=name, description=description, created_at=now, updated_at=now)
        .on_conflict_do_nothing(index_elements=[table.c.id])
    )


def initialize_company_details(
    sess: Any, table: Any, name: str, description: Optional[str], *, update_existing: bool = True
) -> Dict[str, Any]:
    """Keep one row: configuration fills or updates it until a human edits it, then never overwrites.

    An edit always moves updated_at past created_at, so equal timestamps mean never edited.
    """
    insert_company_if_missing(sess.connection(), table, name, description)
    now = int(time.time())
    current = sess.execute(select(table).where(table.c.id == "company")).one()._mapping
    # A manager without explicit settings may create the row, but never replace another deployment's settings.
    if not update_existing:
        return dict(current)
    if current["created_at"] != current["updated_at"] or (current["name"], current["description"]) == (
        name,
        description,
    ):
        return dict(current)
    # Moves both timestamps: they stay equal, and a client holding the old version gets a conflict.
    stamp = max(now, current["updated_at"] + 1)
    sess.execute(
        table.update()
        .where(
            table.c.id == "company",
            table.c.created_at == current["created_at"],
            table.c.updated_at == current["updated_at"],
        )
        .values(name=name, description=description, created_at=stamp, updated_at=stamp)
    )
    return dict(sess.execute(select(table).where(table.c.id == "company")).one()._mapping)


def update_company_details(
    sess: Any, table: Any, expected_updated_at: int, fields: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Reject stale edits atomically, including two edits made within one second."""
    validate_company_details(fields)
    if not fields:
        row = sess.execute(
            select(table).where(table.c.id == "company", table.c.updated_at == expected_updated_at)
        ).first()
    else:
        row = sess.execute(
            table.update()
            .where(table.c.id == "company", table.c.updated_at == expected_updated_at)
            .values(**fields, updated_at=max(int(time.time()), expected_updated_at + 1))
            .returning(table)
        ).first()
    return dict(row._mapping) if row is not None else None


def attention_candidates(
    sess: Any, projects: Any, tasks: Any, goals: Any, read_projects: bool, goal_id: Optional[str]
) -> List[Dict[str, Any]]:
    """Read only records that can hold a decision, excluding archived parents and blocked Project work."""

    def visible(stmt, table):
        stmt = stmt.where(table.c.deleted_at.is_(None))
        if goal_id is not None:
            stmt = stmt.where(table.c.goal_id == goal_id)
        return active_parents(stmt, table, goals) if goals is not None else stmt.where(table.c.goal_id.is_(None))

    rows: List[Dict[str, Any]] = []
    if read_projects and projects is not None:
        stmt = select(
            projects.c.id,
            projects.c.name,
            projects.c.user_id,
            projects.c.outcome,
            projects.c.status,
            projects.c.goal_id,
            projects.c.created_at,
            projects.c.transitions,
        ).where(projects.c.status == "proposed")
        rows.extend(dict(row) for row in sess.execute(visible(stmt, projects)).mappings())
    if tasks is not None:
        stmt = select(
            *(
                tasks.c[name]
                for name in (
                    "id",
                    "title",
                    "brief",
                    "user_id",
                    "origin",
                    "routine_id",
                    "goal_id",
                    "project_id",
                    "status",
                    "transitions",
                    "result",
                    "created_at",
                    "executor_type",
                    "executor_id",
                    "job_id",
                )
            )
        )
        stmt = stmt.where(
            or_(
                tasks.c.status.in_(("in_review", "backlog")),
                and_(tasks.c.status == "in_progress", tasks.c.result["status"].as_string() == "ERROR"),
            )
        )
        if projects is None:
            stmt = stmt.where(tasks.c.project_id.is_(None))
        else:
            stmt = stmt.outerjoin(projects, tasks.c.project_id == projects.c.id).where(
                or_(
                    tasks.c.project_id.is_(None),
                    and_(projects.c.id.is_not(None), projects.c.deleted_at.is_(None), projects.c.status != "cancelled"),
                )
            )
            stmt = stmt.add_columns(projects.c.status.label("project_status"))
        rows.extend(dict(row) for row in sess.execute(visible(stmt, tasks)).mappings())
    return rows
