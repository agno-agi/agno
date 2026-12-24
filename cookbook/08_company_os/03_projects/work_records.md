# Project and task records

[Company OS](../) · [Examples in this section](./)

| File | Demonstrates |
| --- | --- |
| [Manage Projects](../03_projects/) | Goal-contained Projects, owner filtering, explicit transitions, soft delete and restore. |
| [Manage Tasks](../04_tasks/) | Assign an executor and track a guide update from proposal to approval. |
| [Work without a Goal](../04_tasks/#work-without-a-goal) | Compare a one-off Task with work attached to a Goal. |
| [Task handoff](../04_tasks/#hand-off-test-results) | Attach a Task and the files the reviewer needs. |
| [Sandboxed engineers](../04_tasks/#inspect-a-repository-in-docker) | Choose Claude or Codex for a repository inspection in Docker. |

A Goal is a standing aim: it has an objective, Sources and Routines,
and no end date. A Goal is optional. A Project is an outcome that finishes, and
it may serve a Goal or none: `goal_id` is optional on `POST /company/projects`
and on `propose_company_project`.

Every Task belongs to a Project. A Task created with no `project_id` goes into
the **Default Project**, the one place for a single piece of work that fits no
other Project, so nobody makes a Project to hold one Task.

The Goal on a Task only says which Goal the Task belongs to. A Task does not
need one.

- A Task in a Project other than the Default one carries that Project's Goal,
  or none when the Project has none. A `goal_id` left out is filled from the
  Project, and a different one is refused.
- A Task in the Default Project carries the `goal_id` it is given, or none. This
  is the same through `POST /company/tasks`, `propose_company_task` and the
  manager.
- A Task and a Project that a Routine proposes carry the Routine's Goal, also
  when the Task names no Project and lands in the Default Project. A Routine is
  refused another Goal.
- A Backlog Task can move between Projects. `project_id: null` moves it to the
  Default Project. A Task that has a Goal keeps it, so it moves only to a
  Project of the same Goal or to the Default Project. A Task with no Goal takes
  the Goal of the Project it moves into.
- `GET /company/tasks?has_goal=false` and `GET /company/projects?has_goal=false`
  list the records with no Goal; `has_goal=true` lists the others.

The Default Project has the fixed id `default` and the name "Default". It is
stored when Company starts and on first use. Project responses carry
`is_default`, true for this Project only. It has no Goal, is always `active`,
is listed like any Project and never finishes: it is not proposed, approved,
completed or cancelled, the Refresh Routine and auto-accept never complete it,
auto-accept never accepts a Task in it (nobody approved it, so such a Task
waits for a person),
and archiving a Goal leaves it in place (the Goal's own Tasks in it are archived
and restored with the Goal). Renaming, editing, a transition and archiving are
each refused with the reason, by the API (422 for an edit, 409 for a transition
or a delete), the tools and a Routine.

Backlog drafts can be created under a `proposed` Project so people
can review the plan. The Project must be approved before its Tasks move to Ready
or start a run; creating a Task directly in Ready also requires approval.
A human transitions a proposed Project to `active`. Project approval
does not accept or execute Tasks. The Default Project needs no approval.
New Backlog proposals reuse an existing Task with the same key.

A database created before this change requires a Goal on every Project and
Task. The 3.3.0 migration removes that requirement; see "Upgrading from agno 3.2.0".
A Task run with no Goal starts like any other, with its brief, its evidence and
what was attached to it, and writes only its own `tasks/<task-id>/` folder. Its
list tools still read Projects and Tasks company-wide, as they do for any Task run.

Routine instructions can make these two approval steps explicit:

> Propose up to three improvements with evidence, expected impact and acceptance
> criteria. Check existing work for duplicates. Create Backlog Tasks under a
> suitable Project, proposing one if needed. Report that a proposed Project
> needs human approval before those Tasks can be accepted or run.
> Do not approve Projects, accept Tasks or execute work.

Projects start `proposed` and move to `active`, then `done`. A Project can be
`cancelled` from any non-terminal state, and its terminal states cannot transition.
Tasks are created in `backlog` by default; `POST /company/tasks` also accepts
`status` set to `ready` (with `executor_type` and `executor_id`, under the same
acceptance checks as the Ready transition) or `cancelled` under an approved Project. Tasks move through
`ready`, `in_progress`, `in_review`, and `done`. Each transition takes `target`
and a non-empty `reason`; history is returned on the record. A Task can move to
Backlog, Ready or Cancelled from any other state, including `done` and `cancelled`.
Backlog clears acceptance so scope can change. In progress is entered only by
starting a run: direct HTTP transitions to In progress return 409 and name the
runs endpoint. While a run attempt is still executing or paused awaiting approval,
moves out of In progress return 409 and name that run's cancel endpoint. In review and Done follow a run;
reaching them from any state other than In progress and In review respectively
requires an earlier run attempt.
A done or cancelled Task cannot reopen inside a done or cancelled Project.

The HTTP routes use `/company/projects` and `/company/tasks`, with the same
CRUD, paging, soft delete and restore conventions as Goals, plus
`POST /{id}/transitions`. Task Ready requests include `executor_type` and
`executor_id`; the API applies the scheduler's caller run-permission check.
Acceptance also validates the executor against the registry, then the published
Studio components in the AgentOS catalog, like the ordinary run routes. Direct Python
callers pass `registry=Registry(...)` to their Company manager.

Project and Task HTTP reads are company-wide for callers with the resource's
read scope, matching Goals. Edits and transitions are collaborative: callers with the resource write
scope can update or transition another creator's work, even with user isolation
enabled. This includes cancellation and returning Tasks to Backlog. The creator
stays unchanged, and transition history records the acting caller. Ready still
requires the caller's executor run permission; accepted Tasks keep their brief,
Project, evidence and executor until returned to Backlog, because an accepted
Task runs under its accepter's permissions. The title stays editable at any
stage (Company tools run by Routines and executors edit Backlog Tasks only).
Delete and restore need the delete scope, not ownership.
New work can use another owner's Goal or Project, with the Task and
Project still required to belong to the same Goal. Manager and storage
methods retain explicit owner filters for direct callers.
