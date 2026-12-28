# Automated work and retention

[Company OS](../) · [Examples in this section](./)

Enabling Company serves eligible registry executors on their ordinary AgentOS
routes (for example, `/agents/{id}/runs`), with the usual run permissions.
Registry-only executors holding `SchedulerTools`, including nested agents in
teams or workflows, are excluded from mounting. Explicitly served components
retain their ordinary routes but cannot serve as Company executors if they hold
`SchedulerTools`.

With Company, `scheduler=True`, and the durable queue configured, the scheduler
creates one managed `Company automation` schedule. This runtime-owned row cannot
be edited, disabled, deleted or manually triggered through schedule APIs or
SchedulerTools; those operations return a refusal. Ordinary Routines remain
editable and pausable. When the scheduler starts without Company configured, it
disables any existing managed automation row before polling; a fresh deployment
without Company creates no such row. Enabling Company again re-enables that row
and preserves its history. Deployments sharing scheduler storage must use the
same Company configuration.

Candidate queries select Backlog, Ready and In progress
Tasks before pagination, leaving completed history out of the pickup scan.
Automatic transitions compare the observed `updated_at` with the stored value,
including SQL NULL for a record that has never been updated. The existing status
and terminal-Task predicates remain in the database UPDATE. `updated_at` uses
epoch seconds: two writes in the same second share that timestamp, while the
status predicate still holds in that window. There are no field snapshots or
child-set comparisons in SQL or Python. A same-second scope edit is therefore
indistinguishable from the checked record. Project completion still refuses any
current non-terminal Task, but child evidence changes do not advance the Project's
timestamp and are not fenced by this comparison.

Each hour it checks Ready Tasks and authorized Routine proposals using the
scheduler's ordinary claims and release. The cadence is
`GoalsConfig(cron="0 * * * *")`. The setting must be a cron
expression; a changed cron is applied to the existing schedule on restart. A tick
records history only when it accepts, dispatches, completes, or recovers work, or
encounters an execution error. Dispatch failures, including unavailable queue
storage or a missing executor, produce failed history with Task-specific reasons,
readable through `/schedules/{id}/runs`. Idle ticks and expected acceptance-policy skips leave no
run rows. Unexpected database errors are recorded even before dispatch starts.
Engineering executors and a previous attempt whose ticket is still active are
expected skips. If a Ready Task's accepting human loses permission, the Task
returns to Backlog with the refusal reason and appears in attention; the failed
tick is recorded once instead of repeating every hour.

Recovery runs before current Routine pause, policy and permission checks. It only
reconciles existing reservations and never enqueues work. A terminal durable run
repairs a missing Task result, including after its Routine is paused or its policy
is revoked. A ticketless Pending row is cancelled. A ticketless Running row is
observed until durable completion or an explicit cancellation request. Absence
from a cancellation registry does not prove that another worker has stopped;
without authoritative liveness evidence, recovery leaves the attempt unresolved.
The conditional database update preserves a concurrent worker's status change.
Task result projection checks the reservation history and writes only while the
attempt has no result, so the first terminal outcome wins. A
reservation with neither a queue ticket nor a run is cancelled on the Task.
Failed or cancelled attempts require a human retry; new dispatch still checks
current actor permissions and the policy fingerprint.
Reservation identity conflicts return HTTP 409, and unavailable original run
stores or recovery executors return HTTP 503. Unrelated session ownership remains
an HTTP 404 refusal.

Consecutive dispatch failures for the same Task state and reason update one failed
schedule-history row. `/company/attention` includes an `automation_failures` list
when actionable failures exist, with `task_id`, `reason` and `count`; `failed`
counts each active streak once. A changed reason, Task move or successful check
ends that streak. Refresh deletes completed automation history after
`GoalsConfig(automation_history_retention_days=30)` days, measured from the most
recent occurrence. The setting must be a positive integer. Routine history and
ordinary executor runs are unaffected. Retention also supports sync and async
MongoDB schedule storage paired with SQL Company storage. Synchronous
`CompanyManager.attention()` can be called from an application event loop.

New dispatch refuses a disabled Task owner and follows the user directory's
configured failure policy. An authorized collaborator can still cancel existing
work after its owner is disabled; recovery can still project a completed result.

[Share a task session](../03_tasks/#share-a-task-session)
shows Alice starting attempt 1 and Bob starting attempt 2. Alice owns both runs.
The `started_by` entries identify who started each attempt.

Starting AgentOS without Company disables an existing automation schedule with
`disabled_reason="company_off"`. Enabling Company again re-enables that row;
other disabled reasons are preserved. GET `/config` exposes `company.dbs` with
the configured Company database id and its Goal, Project, Task, and Source
tables. The `company` key is null when Company is off. YAML Goal declarations
can share their `company` section with optional `display_name` and `dbs` display
overrides.

The tick stops admitting work 240 seconds after its claim, before the scheduler's
default 300-second stale-lock threshold. It checks again after IO and before
acceptance or dispatch, without cancelling a database transaction. Releases match
both the worker ID and the claim timestamp on the built-in scheduler adapters,
so an expired invocation cannot release a later claim by that same worker.

Try [scheduled pickup](../03_tasks/#let-the-scheduler-pick-up-ready-work)
or [a bounded policy](../05_routines/#accept-one-task-from-a-release-review).
The examples use a one-minute automation check. The poller claims the schedule
and Tasks enter the ordinary executor run route and durable queue. A pending submission retains its original
attempt on restart. The queue owns execution retry limits; new ticks do not
start additional attempts for running or failed Tasks. A human can request a
retry using the existing run route. Returning queued work to Backlog prevents
its executor from starting. Once a Task has been accepted, returning it to
Backlog requires fresh human acceptance before another pickup; automation does
not treat it as a new proposal. This also applies to automatic policy withdrawals.
The distinct-Task policy budget is unchanged. Successful work remains In review.

An authenticated human needs `routines:write`, `schedules:write`, `tasks:write`,
`wiki:read`, and run permission for both the Routine target and the proposed Task
executor. Automatic acceptance rechecks wiki access before and after required
checks, so missing or revoked access leaves the proposal in Backlog without
spending its acceptance budget or queuing a run.
POST `/company/routines` accepts `auto_accept` at creation; PATCH
`/company/routines/{id}` can authorize, edit, or revoke it. For example, replace
the IDs below with real records and PATCH this body:

```json
{
  "auto_accept": {
    "default_executor": "writer",
    "executors": ["writer"],
    "source_ids": ["release-notes"],
    "work_scope": {
      "goal_ids": ["documentation"],
      "project_ids": ["release-documentation"]
    },
    "required_checks": ["project_active", "has_source_evidence", "executor_registered"],
    "limits": {"max_acceptances": 5, "expires_at": 1798761600}
  }
}
```

A policy's executor is a default, and it is agent `miniagent` when left out. A
proposal with no executor runs on the policy's executor. A proposal that names an
executor runs on that one, when it is registered and passes the executor checks;
otherwise it waits for a person. A policy saved before `approve_projects` existed
keeps its earlier rule: its executor is fixed, and a proposal that names another
waits for a person. A proposal must belong to the Routine's Goal and
carry the framework's Routine origin. `propose_company_task` and
`intake_goal_source` can create Backlog drafts in a proposed Project and name a
proposed executor; neither can accept work. Source IDs and work scope are optional bounds. Omitted Source/scope
bounds impose no additional restriction; an empty allowed-ID list permits no matching work.
`project_ids` can include `null` for legacy Tasks without a Project; new Tasks require a Project. Unknown fields and
check names fail closed. A Source bound requires verified reader evidence.
Omitting `required_checks` defaults to `["executor_registered"]`; an explicit
empty check list is rejected. Every policy therefore runs at least one server-side
check. `limits` is optional. When it is given, `limits.expires_at` is required and
must be a UTC epoch-second timestamp in the future.
Automatic executors must be local and have a database for durable run storage.

| Built-in required check | Server-side fact checked |
| --- | --- |
| `project_active` | The proposal's Project exists, belongs to the same Goal, and is active. Independent Tasks fail this check. |
| `has_source_evidence` | Evidence names an existing Source in this Goal; a fresh read through its configured reader matches each content hash and link. An asserted hash or `passed` field is insufficient. |
| `executor_registered` | The proposed executor exists in the current registry, or as a published Studio component, and passes the ordinary Company executor checks. Registry validation is also mandatory for every acceptance and dispatch. |

`limits.max_acceptances` defaults to **1**. Each distinct Task counts at most
once per policy version, including archived Tasks; returning a Task to Backlog
and re-accepting it under the same policy does not spend another slot. The version
is a fingerprint of the executor, Source/work scope, checks and limits. Editing
that content (including raising a limit) starts a new version with its own budget.
Re-sending the same policy, refreshing a token, changing instructions or restarting
does not change the version or revoke its in-flight acceptances. The existing
Goal row serializes accounting on SQLite and PostgreSQL so concurrent ticks
cannot exceed the limit. An early budget check skips exhausted proposals before
reading Sources or running application checks; the transaction still checks the
limit again. Changing the policy opens the new version's budget on the next tick.
Other failed checks are retried because server facts may change. Cheap built-in
checks and application checks run before Source IO. Source bounds
and `has_source_evidence` share one fresh evidence read per acceptance.

Applications can add checks with
`GoalsConfig(acceptance_checks={"custom_check": callable})`. Every built-in
and custom callable has the same `(task, manager)` signature: a copy of the
proposal and the sync or async Company manager for the configured database.
A callable may be sync or async and must return exactly `True` to pass. Errors,
false results, and missing names keep the proposal in Backlog. Built-in names
cannot be overridden. Registration is application code, never a Routine payload
or agent tool operation.

PATCH `{"auto_accept": false}` to revoke. Every tick reloads the schedule,
checks the saved human's current authority using the scheduler's authorization
conventions, and repeats the checks before acceptance. Changed or revoked
policies also block already accepted automatic work at dispatch and in the
queue. An unchanged Ready Task whose policy was withdrawn returns to Backlog
with the reason in its transition history, so it is visible for human attention.
Human acceptance snapshots use the same scheduler convention: stored-role
changes are re-evaluated; token-scope grants retain their saved scopes. Tasks
accepted before snapshots were introduced need fresh acceptance before pickup.
A disabled human cannot authorize automatic work through the user directory.
The Routine API validates executor registration and check names before saving a
policy; unknown names return 422. Generic schedule mutations of Company Routines
return 409: edit them through `/company/routines`. Direct Python ScheduleManager
payload writes strip acceptance grants; only the human API can issue them after
checking the caller's authority.

In a local deployment with authentication disabled, API callers are trusted
operators, as for the existing scheduler. A Routine declared in the deployment's
own code or YAML may carry `auto_accept`; see [automatic acceptance](acceptance.md).
`POST /company/setup` and the chat tools that create Goals cannot.
Executors and Mini Agent hold no `schedules:write` or SchedulerTools.
Private authorization is removed from public payloads and executor input;
Routine metadata is data, never a source of broader executor authority.

## Refresh, completion and retention

`refresh_company_goal` proposes completion for active Projects with at least
one Task and only terminal Tasks. Each proposal is a versioned page under
`project-completion/`; unchanged scans do not rewrite it. New open work withdraws
the proposal. A human accepts it through the existing Project transition route.
Refresh cannot transition a Project. Moving a Project to Done returns 409 with
the open Task names and ids until every visible Task is Done or Cancelled. Tasks
archived while still open don't count, and restoring one into a Done or
Cancelled Project is refused as open work.

Goals store `metadata.archive_window_days`, default 14. Refresh soft-archives
Done and Cancelled Projects and Tasks whose last update is strictly older than
that window, falling back to creation time when no update exists. The delete
transaction rechecks age and terminal state. Project retention uses the same
cascading archive as manual archive: it refuses Ready, In progress or In review
Tasks, and archives remaining children even if their own updates are newer.
Refresh processes qualifying Projects before standalone Tasks, so a single
maintenance pass preserves the Project's cascade as one restorable group.
Restoring the Project restores only children taken by that cascade; Tasks
independently archived before that pass stay archived. Retention skips terminal
Projects that still contain visible Backlog work and refuses active Tasks. New
open Tasks cannot be added or moved into Done or Cancelled Projects.
Restore retains the lifecycle and starts a fresh retention window. Archived
records leave normal lists, grouped counts and execution. Read an individual
record with `include_deleted=true` for inspection; lists still hide children
of archived parents, so restore the parent first.
Refresh removes expired generated `summary.md` and completion-proposal pages
through version-guarded filesystem deletion; a concurrent replacement is kept.
Every other page is kept. The Refresh Skill updates status.md to reflect the remaining work.

The maintenance tool requires Routine authority, Goal ownership when
isolation applies, `goals:read`, `projects:read`, `projects:delete`,
`tasks:read`, `tasks:delete`, `wiki:read` and `wiki:write` on the saved caller.
No scheduler-write grant is added. Super Agent does not receive maintenance
or outbound Summary tools; Routines use them on Mini Agent. Existing schedule instructions retain the scheduler's
snapshot behavior; apply the revised Refresh Skill through an authorized PATCH.

Goals, Projects and Tasks list routes accept `sort_by=updated_at` and
`sort_order=asc|desc`. Activity ordering uses creation time for records without
an update and a deterministic id tie-breaker, before pagination. Omitting these
parameters preserves the existing creation-time descending order.

Optional Company tool arguments accept `null` for omission. Empty strings are
normalized to omission as well; omitted pagination uses 20 results on page 1.
Required identifiers and titles still require valid values.

Async PostgreSQL derives its default database ID from the connection URL and
schema, like synchronous PostgreSQL. Async SQLite already derives a stable ID
from its connection details. Reuse those details (or an explicit stable `id`)
after restart and across replicas so saved run database references resolve.
This does not rewrite references saved with older randomly generated IDs;
retaining a known old ID explicitly is necessary for those references.
