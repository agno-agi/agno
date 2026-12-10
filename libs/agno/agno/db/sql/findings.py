"""Finding transactions shared by the synchronous and asynchronous SQL adapters."""

import time

from sqlalchemy import func, select

from agno.db.schemas.findings import FINDING_EVIDENCE_CHANGED, FindingLimitReached
from agno.db.sql.company import (
    active_parents,
    existing_task_proposal,
    lock_goal,
    require_project,
    require_proposal_source,
)


def create_finding(sess, goals, findings, sources, tasks, projects, finding, source_rows, task):
    goal_id = finding["goal_id"]
    lock_goal(sess, goals, goal_id)
    for source in source_rows:
        require_proposal_source(sess, sources, goal_id, source, changed_message=FINDING_EVIDENCE_CHANGED)

    on_goal = select(findings).where(findings.c.goal_id == goal_id)
    existing = sess.execute(on_goal.where(findings.c.dedupe_key == finding["dedupe_key"])).mappings().first()
    if existing is not None:
        return dict(existing)

    # A single earlier Finding must cover every link. A union of unrelated Findings is insufficient.
    links = {item["link"] for item in finding["evidence"]}
    cited = select(findings.c.id, findings.c.evidence).where(findings.c.goal_id == goal_id)
    for previous_id, evidence in sess.execute(cited.order_by(findings.c.created_at, findings.c.id)):
        if links.issubset(item["link"] for item in evidence):
            return dict(sess.execute(on_goal.where(findings.c.id == previous_id)).mappings().one())

    schedule_run_id = finding.get("schedule_run_id")
    same_run = (
        findings.c.schedule_run_id == schedule_run_id
        if schedule_run_id is not None
        else findings.c.reported_by_run_id == finding["reported_by_run_id"]
    )
    count = sess.scalar(select(func.count()).select_from(findings).where(same_run))
    if count >= 3:
        raise FindingLimitReached("A Routine may report at most three Findings per run")
    if task is not None:
        previous_task = existing_task_proposal(sess, tasks, task)
        if previous_task is None:
            require_project(sess, projects, task["project_id"], goal_id, "backlog")
            sess.execute(tasks.insert().values(**task))
        else:
            # Intake and Findings hold the same Goal lock while choosing or creating the proposal.
            finding = {**finding, "task_id": previous_task["id"]}
            metadata = previous_task.get("metadata") or {}
            if not metadata.get("finding_id"):
                sess.execute(
                    tasks.update()
                    .where(tasks.c.id == previous_task["id"])
                    .values(
                        metadata={**metadata, "finding_id": finding["id"]},
                        updated_at=max(int(time.time()), (previous_task.get("updated_at") or 0) + 1),
                    )
                )
    row = sess.execute(findings.insert().values(**finding).returning(findings)).mappings().one()
    return dict(row)


def get_finding(sess, goals, findings, finding_id):
    stmt = active_parents(select(findings), findings, goals).where(findings.c.id == finding_id)
    row = sess.execute(stmt).mappings().first()
    return dict(row) if row is not None else None


def get_findings(sess, goals, findings, goal_id, limit, page):
    if limit < 1 or page < 1:
        raise ValueError("limit and page must be positive")
    stmt = active_parents(select(findings), findings, goals).where(findings.c.goal_id == goal_id)
    total = sess.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = stmt.order_by(findings.c.created_at.desc(), findings.c.id.desc()).limit(limit).offset((page - 1) * limit)
    return [dict(row) for row in sess.execute(stmt).mappings()], total


def acknowledge_finding(sess, goals, findings, finding_id, acknowledged_by, interface="api", location=None):
    stmt = active_parents(findings.update(), findings, goals).where(
        findings.c.id == finding_id, findings.c.acknowledged_at.is_(None)
    )
    sess.execute(
        stmt.values(
            acknowledged_at=int(time.time()),
            acknowledged_by=acknowledged_by,
            acknowledgement_interface=interface,
            acknowledgement_location=location,
        )
    )
    return get_finding(sess, goals, findings, finding_id)


def acknowledge_proposal(sess, findings, task, fields, finding_id):
    from agno.db.schemas.tasks import _finding_needs_approval

    # A proposal is settled by the person who accepts it, or who rejects it from Backlog.
    rejected = fields["status"] == "cancelled" and task["status"] == "backlog"
    decided_by = fields["transitions"][-1].get("user_id") if rejected else fields.get("accepted_by")
    if (fields["status"] != "ready" and not rejected) or not decided_by or not _finding_needs_approval(task):
        return
    acknowledge_linked_finding(sess, findings, task, finding_id, decided_by, fields["updated_at"])


def acknowledge_linked_finding(sess, findings, task, finding_id, actor, accepted_at):
    if (task.get("metadata") or {}).get("finding_id") != finding_id:
        return
    sess.execute(
        findings.update()
        .where(
            findings.c.id == finding_id,
            findings.c.task_id == task["id"],
            findings.c.goal_id == task["goal_id"],
            findings.c.acknowledged_at.is_(None),
        )
        .values(
            acknowledged_at=accepted_at,
            acknowledged_by=actor,
            acknowledgement_interface="api",
        )
    )


def link_finding_task(sess, goals, findings, finding_id, task_id):
    """Show a Task on the Finding it came from. A Finding that already shows a Task keeps that one."""
    stmt = active_parents(findings.update(), findings, goals).where(
        findings.c.id == finding_id, findings.c.task_id.is_(None)
    )
    sess.execute(stmt.values(task_id=task_id))
    return get_finding(sess, goals, findings, finding_id)
