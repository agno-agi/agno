"""Finding transactions shared by the synchronous and asynchronous SQL adapters."""

import json
import time

from sqlalchemy import column, func, or_, select, table, text, type_coerce
from sqlalchemy.dialects.postgresql import JSONB

from agno.db.schemas.findings import FINDING_EVIDENCE_CHANGED, FindingLimitReached
from agno.db.schemas.tasks import task_finding_id
from agno.db.sql.company import (
    active_parents,
    existing_task_proposal,
    lock_goal,
    require_project,
    require_proposal_source,
)


def prepare_evidence_index(conn, findings):
    """Install the link lookup on first write, including evidence saved by earlier versions."""
    dialect = conn.dialect
    names = dialect.identifier_preparer
    source = names.format_table(findings)
    if dialect.name == "postgresql":
        from agno.db.utils import bound_index_name

        index = names.quote_identifier(bound_index_name("PostgresDb", findings.name, "_evidence_gin"))
        qualified = f"{names.quote_schema(findings.schema)}.{index}" if findings.schema else index
        if conn.scalar(select(func.to_regclass(qualified))) is None:
            # Serialize cold installs across processes before any Goal lock is taken.
            conn.execute(select(func.pg_advisory_xact_lock(func.hashtext(qualified))))
            conn.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS {index} ON {source} USING gin (evidence jsonb_path_ops)")
        return

    # SQLite cannot index json_each directly. A trigger keeps the reverse lookup current
    # even when an older process writes a Finding. Take the writer lock before checking it.
    links = names.quote_identifier(findings.name + "_evidence_links")
    trigger_name = findings.name + "_index_evidence"
    trigger = names.quote_identifier(trigger_name)
    conn.exec_driver_sql(f"UPDATE {source} SET id=id WHERE 0")
    if conn.scalar(text("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=:name"), {"name": trigger_name}):
        return
    if conn.scalar(
        text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
        {"name": findings.name + "_evidence_links"},
    ):
        # Only rebuild our own lookup after its parent table was dropped and recreated.
        foreign_keys = conn.exec_driver_sql(f"PRAGMA foreign_key_list({links})").mappings()
        if not any(
            fk["table"] == findings.name and fk["from"] == "finding_id" and fk["to"] == "id" for fk in foreign_keys
        ):
            raise ValueError(f"Finding evidence index table {links} is already in use")
        conn.exec_driver_sql(f"DELETE FROM {links}")
    conn.exec_driver_sql(
        f"CREATE TABLE IF NOT EXISTS {links} (goal_id TEXT, link TEXT, finding_id TEXT, "
        f"PRIMARY KEY (goal_id, link, finding_id), FOREIGN KEY(finding_id) REFERENCES {source}(id) ON DELETE CASCADE) WITHOUT ROWID"
    )
    conn.exec_driver_sql(
        f"INSERT OR IGNORE INTO {links} SELECT f.goal_id, json_extract(e.value, '$.link'), f.id "
        f"FROM {source} AS f, json_each(f.evidence) AS e"
    )
    insert = (
        f"INSERT OR IGNORE INTO {links} SELECT NEW.goal_id, json_extract(value, '$.link'), NEW.id "
        "FROM json_each(NEW.evidence)"
    )
    remove = f"DELETE FROM {links} WHERE goal_id=OLD.goal_id AND finding_id=OLD.id"
    conn.exec_driver_sql(f"CREATE TRIGGER {trigger} AFTER INSERT ON {source} BEGIN {insert}; END")
    for suffix, operation, sql in (
        ("_delete", "DELETE", remove),
        ("_update", "UPDATE OF goal_id, id, evidence", f"{remove}; {insert}"),
    ):
        name = names.quote_identifier(trigger_name + suffix)
        conn.exec_driver_sql(f"CREATE TRIGGER {name} AFTER {operation} ON {source} BEGIN {sql}; END")


def _matching_evidence(sess, findings, goal_id, links):
    """Find the earliest single Finding covering every distinct cited link."""
    stmt = select(findings).where(findings.c.goal_id == goal_id)
    if sess.get_bind().dialect.name == "postgresql":
        stmt = stmt.where(type_coerce(findings.c.evidence, JSONB).contains([{"link": link} for link in links]))
    else:
        index = table(findings.name + "_evidence_links", column("goal_id"), column("link"), column("finding_id"))
        selected = func.json_each(json.dumps(sorted(links))).table_valued("value")
        matches = (
            select(index.c.finding_id)
            .where(index.c.goal_id == goal_id, index.c.link.in_(select(selected.c.value)))
            .group_by(index.c.finding_id)
            .having(func.count() == len(links))
        )
        if links:
            stmt = stmt.where(findings.c.id.in_(matches))
    return sess.execute(stmt.order_by(findings.c.created_at, findings.c.id).limit(1)).mappings().first()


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
    duplicate = _matching_evidence(sess, findings, goal_id, links)
    if duplicate is not None:
        return dict(duplicate)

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
            if not task_finding_id(previous_task):
                key = "_agno_finding_id" if "finding_id" in metadata else "finding_id"
                sess.execute(
                    tasks.update()
                    .where(tasks.c.id == previous_task["id"])
                    .values(
                        metadata={**metadata, key: finding["id"]},
                        updated_at=max(int(time.time()), (previous_task.get("updated_at") or 0) + 1),
                    )
                )
    row = sess.execute(findings.insert().values(**finding).returning(findings)).mappings().one()
    return dict(row)


def attention_findings(sess, goals, findings, goal_id, finding_ids, task_ids, include_evidence, counts_only):
    """Select pending identities for counts, or hydrate only the visible page of Attention."""
    if counts_only:
        # Keep linked Tasks and Routine identities so the caller can apply the same visibility and grouping as items.
        keys = (findings.c.goal_id, findings.c.routine_id, findings.c.task_id, findings.c.acknowledged_at)
        stmt = (
            select(*keys, func.count().label("finding_count"))
            .where(findings.c.acknowledged_at.is_(None))
            .group_by(*keys)
        )
    elif finding_ids is None and task_ids is None:
        stmt = select(
            findings.c.id,
            findings.c.goal_id,
            findings.c.routine_id,
            findings.c.task_id,
            findings.c.created_at,
            findings.c.acknowledged_at,
        ).where(findings.c.acknowledged_at.is_(None))
    else:
        stmt = select(
            findings.c.id, findings.c.goal_id, findings.c.task_id, findings.c.title, findings.c.why_it_matters
        )
        if include_evidence:
            stmt = stmt.add_columns(findings.c.evidence)
        stmt = stmt.where(or_(findings.c.id.in_(finding_ids or []), findings.c.task_id.in_(task_ids or [])))
    if goal_id is not None:
        stmt = stmt.where(findings.c.goal_id == goal_id)
    return [dict(row) for row in sess.execute(active_parents(stmt, findings, goals)).mappings()]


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
    if task_finding_id(task) != finding_id:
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
