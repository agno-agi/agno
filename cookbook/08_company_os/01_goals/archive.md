# Archive and restore

[Company OS](../) · [Examples in this section](./)

| File | Demonstrates |
| --- | --- |
| [Archive a Goal](../01_goals/#archive-a-goal-and-its-work) | Restore related Projects and Tasks while keeping an earlier draft archived. |

Archiving a Goal archives all its active Projects and Tasks. Archiving a
Project archives its active Tasks. Every cascaded child's `transitions` history
records an `action: "archive"` event with `archived_by: {type, id}` naming the
parent. Lifecycle status stays unchanged. Restore brings back only those
children; records archived separately or before the parent stay archived.
Restore the parent before restoring individual children.

A Goal or Project with Ready, In progress, or In review Tasks refuses archive.
Tasks that were separately archived don't count, since lists and counts hide them.
The API returns 409 with `detail.message` and `detail.tasks`, an array of `{id,
title}` objects. Managers raise `ValueError` with the same detail dictionary.
Finish or cancel that work first. Backlog Tasks may move to another active
Project in the same Goal using `PATCH /company/tasks/{id}` with `project_id`;
Goal membership is immutable.

Project and Task lists always hide children of archived parents, including when
`include_deleted=true`. Totals and pagination follow the same visibility rule.
Use `include_deleted=true` on the parent's own list to find it, or read an
individual archived record with that flag. Cascades and restores run in one
database transaction; refusal leaves the entire hierarchy unchanged.

Standalone Task archive and restore change visibility without adding lifecycle
transitions, preserving acceptance for an existing queued run. Restore closes an
archive history event only when one was recorded by a cascade. Returning to
Backlog or otherwise changing acceptance still invalidates an old queue ticket.
For records archived by older versions that left live children behind, restore
the parent before editing or restoring those children; individual reads remain
available with `include_deleted=true`.

Cascade writes currently update each child inside one transaction. Large archives
hold the Goal lock until all child updates finish; bulk-update optimization is
a separate follow-up. The list-page query bound is independent of archive size.

Goal and Project reads also carry `counts`. A Goal has `counts.projects`
(the number of proposed or active Projects), `counts.routines` and
`counts.sources` (non-archived Routines and Sources), `counts.findings`
(Findings not yet acknowledged) and `counts.tasks` with integer
`backlog`, `ready`, `in_progress`, `in_review`, `done`, and `cancelled` fields.
A Project has the same `counts.tasks` object. Missing statuses are zero.
Archived children and children of archived parents contribute nothing, even
when the parent's own read includes archived records. Managers and HTTP use
`BaseDb.get_goal_counts(ids)` or `get_project_counts(ids)` and their async
twins, issuing one grouped query for the entire returned page. A warmed list
page uses three SQL statements in total, regardless of the number of cards.

The Goal count matches `GET /company/goals/{id}/findings?acknowledged=false`.
Sharing a Finding in Slack clears it from the Inbox. It still counts on the
Goal until someone acknowledges it. The API and Company tools return zero
for Findings the caller cannot read, including when the caller lacks `findings:read`.

New Findings tables have a partial index on `goal_id` for unacknowledged rows.
If your database already has a Findings table, add this index once. For
PostgreSQL with the default names, run this outside a transaction so writes
can continue during the build.

```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_agno_company_goals_findings_goal_id
ON ai.agno_company_goals_findings (goal_id)
WHERE acknowledged_at IS NULL;
```

For SQLite, omit `CONCURRENTLY` and the `ai.` schema prefix. Adjust the schema
and table names if you configured a custom database schema or Goals table.
