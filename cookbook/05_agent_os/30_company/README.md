# Company Goals

Manage standing responsibilities with SQLite for development.
PostgreSQL is supported for production, with the same sync and async methods.

| File | What it teaches |
| --- | --- |
| `01_manage_goals.py` | Create two owners' Goals, list unscoped or by owner, soft-delete, inspect and restore. |
| [`07_heartbeat.py`](07_heartbeat.py) | Read a Source, check its last read time and deduplicate a Task across scans without a model call. |
| [`10_customer_feedback/`](10_customer_feedback/README.md) | Live GPT-6.1 Sol feedback review, human acceptance, and a saved product brief through the AgentOS UI. |
| `21_github_source.py` | A GitHub repository's issues as a Source: a Routine on Mini Agent proposes Tasks with an issue link as evidence, and a second run proposes nothing twice. With `--chat`, a person asks Super Agent to monitor the repository and it creates the Goal, the Source and the Routine. Needs PostgreSQL and `OPENAI_API_KEY`. |
| [`23_findings.py`](23_findings.py) | Connect two pilot updates, inspect the evidence, acknowledge a Finding and scan again. Uses temporary SQLite and `OPENAI_API_KEY`. |
| [`24_agent_findings.py`](24_agent_findings.py) | Report a company-wide observation, then report and acknowledge a Finding on a Goal. Uses temporary SQLite and `OPENAI_API_KEY`. |
| [`25_slack_findings.py`](25_slack_findings.py) | Connect updates from separate Slack channels or two Markdown files on a local AgentOS. Super Agent can share the Finding in its proactive channel and answer questions in the thread. |

Run with the development environment:

```bash
.venv/bin/python cookbook/05_agent_os/30_company/01_manage_goals.py
```

## Enable Goals

With `AgentOS(db=db, manager=OSManager(model=model))`, you can create Goals in
chat or over HTTP. To declare a Goal at startup, pass a list.

```python
from agno.goals import Goal
from agno.os import AgentOS, OSManager

docs = Goal(id="docs", name="Improve our documentation")
agent_os = AgentOS(db=db, manager=OSManager(model=model), goals=[docs])
```

Without a manager, use `AgentOS(db=db, goals=[docs])` or pass `goals=[]` to start
without declarations. To use a separate database or model for Goals, import
`GoalsConfig` from `agno.os` and pass `goals=GoalsConfig(db=goals_db, model=mini_model, goals=[docs])`.
Super Agent still needs its own synchronous AgentOS database.

The earlier `company=CompanyConfig(...)` and `agno.company` imports still work.
Use either `goals=` or `company=` in Python. To turn Goals off, remove any
Goals or Company settings from YAML and pass `goals=False`. Saved work remains
in the database. See the [manager upgrade notes](../29_manager/README.md).

If you switch from explicit to automatic Goals, check `GET /company/routines`.
A Routine that uses a registry-only executor reports `executor_unavailable_reason`
and keeps its saved schedule. To make it runnable, serve the executor on AgentOS
or change the Routine to use a served executor with `PATCH /company/routines/{id}`.

The routes are `GET` and `POST /company/goals`, `GET`, `PATCH` and
`DELETE /company/goals/{id}`, and `POST /company/goals/{id}/archive` and `/restore`.
Lists return `{data, meta}` with `limit` and `page`; reads accept
`include_deleted=true`. Lists take `show=active` (default), `show=archived` or `show=all`;
`include_deleted=true` is the older name for `show=all`, and `show` wins when both are sent.
Archive and restore require `goals:delete`. Delete requires `agent_os:admin`, on every Company resource.

Archive and delete are separate on Goals, Projects, Tasks, Sources and Routines:

| Action | Route | Result |
|---|---|---|
| Archive | `POST /company/{goals,projects,tasks,sources,routines}/{id}/archive` | Hidden from lists. Restore brings it back. |
| Restore | `POST /company/{...}/{id}/restore` | The archived record is active again. |
| Delete | `DELETE /company/{...}/{id}` | Gone for good. An archived record can be deleted. |
| Bulk archive | `POST /company/{goals,projects,tasks,routines}/archive` with `{"ids": [...]}` | One `{id, status_code, detail}` per id. A refused record does not stop the rest. |
| Bulk delete | `DELETE /company/{goals,projects,tasks,routines}` with `{"ids": [...]}` | One `{id, status_code, detail}` per id. A refused record does not stop the rest. |

Delete archives first, so it refuses what archive refuses: a Goal or Project with Ready, In progress
or In review Tasks returns 409 with the Tasks. A Task in progress returns 409 until its run is cancelled.
Deleting a Goal removes its Projects, Tasks, Sources, Findings and Routines with their run history.
Deleting a Project removes its Tasks. Sessions, run history of agents, and files a Task wrote are kept.

Archiving a Goal archives its Routines with it and keeps their run history. It returns 409 while one
of them is running. Restoring the Goal brings back its Projects, Tasks and those Routines. A Routine
that was already archived stays archived. A scheduled Routine that was enabled comes back paused;
resume it with `POST /company/routines/{id}/resume`.
Read and create/update require `goals:read` and `goals:write` respectively.

`CompanyManager` takes a sync database; `AsyncCompanyManager` takes an async
database and exposes the same methods as coroutines. `list()` returns rows and
a total. `user_id=None` is unscoped; a string filters by owner before paging.
The HTTP layer records the authenticated caller as the creator. Company records
are shared: reads need the read scope and writes need the write or delete scope,
whoever created the Goal. User isolation does not restrict Company records.

### Inspect Source activity and Routine runs

`GET /company/sources?goal_id={id}` returns `last_read_at` in Unix seconds.
It starts as `null` and resets when the reader changes. A successful index
scan or document read updates it, including reads outside Routines. Listing
Sources, echoing a website URL without fetching it and failed reads leave it
unchanged. Reads preserve the Source's edit time in `updated_at`. If AgentOS
cannot save the timestamp, it logs a warning and still returns the read result.

In `GET /company/routines/{id}/runs`, a run that reported Findings includes
`output.findings`. Each reported Finding has an `id`, `key` and `created` flag.
Use `GET /company/findings/{id}` for the full text and evidence. A repeat
report has `created: false`. A limit notice has `limit_reached: true` and no ID.

### Report and acknowledge Findings

Super Agent and agents with `CompanyTools` can report a Finding directly.
For a company-wide observation, omit `goal_id`. You can report before any
Goals or Sources exist. Explain the basis of the observation in the Finding.
If you cite Sources, use complete documents read with `read_goal_source` in
the current run. To report on a Goal, pass its `goal_id` and cite at least
one document from its Sources. Source pages stay in the conversation even
when tool results are offloaded. Each read counts toward the tool call limit.
If a page returns `next_content_offset`, continue reading from that offset
before citing the document.

Each key identifies one discovery within a Goal or within company-wide
history. Direct reports record the agent or team and run ID. A Routine
always uses its configured Goal and records its Routine and schedule run IDs.
The three-Finding limit covers a whole run, including reports across scopes.
Members and steps in one Routine share that limit.

Outside a Routine, `list_goal_findings()` and an unfiltered `GET /company/findings` return
only Findings without a Goal. Pass a Goal ID or use
`GET /company/goals/{goal_id}/findings` for one Goal. Shared Attention shows
both. At the database level, `get_findings()` lists both and
`get_findings(company_only=True)` filters to company-wide observations.

To see one Routine's work across all its runs, use its ID from `GET /company/routines`.

- `GET /company/tasks?routine_id={id}` lists Tasks the Routine proposed.
- `GET /company/findings?routine_id={id}` lists Findings the Routine reported.
- `GET /company/goals/{goal_id}/findings?routine_id={id}` restricts those Findings to one Goal.

The filter applies before pagination and combines with `status` for Tasks or
`acknowledged` for Findings. Repeated reports of the same record appear once.
See [the heartbeat example](07_heartbeat.py) for both requests.

With `findings:read` and `findings:write`, an agent or Routine can call
`acknowledge_goal_findings(goal_id="pilots", finding_id="...")` for one Finding
or `acknowledge_goal_findings(goal_id="pilots", all_findings=True)` for all.
Routines need the `report-finding` skill and can only acknowledge Findings on their
own Goal. Ask for this explicitly in the Routine instructions.
Acknowledgement clears shared Attention for everyone
and preserves the first acknowledgement, delivery receipts and Goal history.
The corresponding requests are `POST /company/findings/{id}/acknowledge` and
`POST /company/goals/{goal_id}/findings/acknowledge`.
To acknowledge only company-wide Findings, use
`acknowledge_goal_findings(all_findings=True)` outside a Routine or
`POST /company/findings/acknowledge`.

### Share Findings in Slack

With proactive checks enabled, Super Agent can share a pending Finding on
an active Goal. Company-wide Findings without a Goal stay in shared Attention
until acknowledged. Confirmed Slack delivery clears shared Attention for
the posted Finding and keeps it in Goal history without acknowledging it.
Tag the bot in the thread to ask a question or explicitly ask it to acknowledge
that Finding.

The default scheduler role includes `findings:read` and `findings:write`.
On an existing deployment, the scheduler needs `findings:read` to share
Findings. A scheduled job that acknowledges them needs both permissions.

### Enable Findings on an existing deployment

AgentOS preserves saved role permissions on upgrade. Before enabling `report-finding`,
check the role of the user or service account that runs the Routine. It needs
`findings:read`, `findings:write` and `sources:read` alongside its existing Goal access.
The Routine and setup APIs return 403 with the missing permission before saving.
When an administrator selects a service account, AgentOS checks that account.
When the administrator clears the selection, it checks the Routine owner.
Permissions are checked again when the Routine runs.
Readers need `findings:read` to see Findings and their evidence. Grant
`findings:write` to anyone who should also report or acknowledge Findings.
Reporting with citations requires `sources:read`.

As an administrator, inspect `GET /authz/roles/{slug}` first. To add missing
permissions, use `PATCH /authz/roles/{slug}/scopes` with the appropriate role name
and body. An upsert replaces an explicit denial for the same scope, so leave out
any permissions you intend to deny.

| Role | Example request body |
| --- | --- |
| Routine worker or person who can acknowledge Findings | `{"upsert":["findings:read","findings:write"]}` |
| Reader | `{"upsert":["findings:read"]}` |

Super Agent checks the caller’s permissions before creating a Routine with
`report-finding`. Without Findings access, it defaults to scanning Sources
and proposing Tasks. Existing Routines keep their configured skills.

Use `skills=["scan-sources", "report-finding"]` for discoveries only. Include
`"propose-task"` if the Routine should also propose work. Adding `report-finding`
to a template keeps the template’s tools. A Finding can cite several Slack
threads. Each Slack Task proposal must cite one thread so repeat scans can
recognize the same work. If a Routine groups threads by mistake, it can recover
by proposing a Task for each thread separately in the same run.

When a Routine reports a Finding, the run output includes its ID, key and
whether it was newly created under `output.findings`. This also works without
`scan-sources`.

### Sync a declared Goal on deploy

By default, AgentOS seeds a Goal once. Enable sync to update its name, objective,
and the Sources and Routines declared on it when the deployment starts. Sync requires a stable ID.
For an existing Goal, copy its ID from the UI or `GET /company/goals`. For example, add
this Goal to the `goals` list on an AgentOS with Slack and Mini Agent configured.

```python
from agno.company import Goal, Routine, Source

triage = Goal(
    id="issue-triage",
    name="Issue triage",
    objective="Triage SDK bugs.",
    sources=[Source(type="slack", reference="#issues")],
    routines=[Routine(name="triage", cron="0 * * * *", instructions="Review new issues.")],
    sync_on_deploy=True,
)
```

Ask Super Agent to “also track #customer-escalations.” If you later change the
Routine instructions in Git to “Group new issues by SDK,” the same hourly Routine
picks up the new instructions. Both Slack channels stay attached. Removing
`#issues` from code leaves its saved Source in place. Declaring it again starts
with a fresh baseline. Give a Source an explicit `id` to keep managing the same
row when you change its reference. Routine names identify Routines within a Goal.

For a Slack Source, the channel and its workspace (`config.team_id`) move together.
If someone points the Source at a different channel in chat or the API, a conflicting
deploy keeps that destination. Other settings, such as the lookback window, can still
sync. An archived Source or Routine picks up pending changes on the first deploy
after restoration, using the same conflict rules.

Routine work, cron and timezone sync independently of pause state and run history.
Auto-accept and service-account selection keep their existing authorization rules.
If an operator authorized a Routine's work, an administrator can approve a change
to that work through the Routine API. Deployment-owned service accounts continue
to run matching work updated in code.

For example, after deploying this declaration, change the objective in Git to
“Triage SDK regressions.” On restart, a Goal that still says “Triage SDK bugs.”
picks up the change. A team that edited the objective to “Triage billing bugs.”
keeps its wording. The name syncs independently. Omitting the objective leaves it
alone. You can add an objective later to a Goal seeded without one. An explicit
`objective=None` declares an empty objective. YAML’s final newline and an editor’s
line endings are ignored when comparing objectives. Internal Markdown layout is preserved.

When several declarations share a Goal ID and any one enables sync, their
explicit names and objectives must agree wherever they overlap. AgentOS reconciles that Goal once per startup.
A field supplied only by a seed-once declaration can initialize a new Goal and
keeps its saved value on later deploys.

On the first deploy with `sync_on_deploy=True`, the explicit Goal name and
objective and the declared Routine work, cron and timezone take effect on existing
records. For example, changing the issue-triage Routine from hourly to
`cron="0 8 * * *", timezone="UTC"` schedules its next run for 08:00 UTC. A paused
Routine stays paused. Existing authorization checks still apply. Review those
declarations before enabling the flag, since they can overwrite earlier customizations.
A Source with different saved settings retains them on first adoption.

Later deploys protect operator edits. When a field conflicts, the startup log names the Goal ID and field. To
resume syncing it, set the saved field to the current declaration through Super
Agent, the UI or the API, or change the declaration to match the saved value
and deploy it. The next change in Git then applies normally.

Each replica applies the declaration it starts with. Finish a rolling deploy with
the intended version. Restarting an older image against the same database can
reapply its declaration, just as a deliberate rollback would.

### Editing a Goal's Sources

Load `GET /company/sources?goal_id=release` with `sources:read`. Use each row's
`id` to edit it with `sources:write`. For example, to correct GitHub Source
`issues` and read issues updated in a 14-day window, send

```http
PATCH /company/sources/issues
Content-Type: application/json

{"reference":"acme/sdk","config":{"days":14,"kinds":["issues"]}}
```

The response contains the saved Source, including its ID, Goal, reference and configuration.
Omit either field to preserve it. An object replaces the editable configuration, and
`"config":null` resets it to reader defaults. A reference must be a nonempty string.
For Slack, edit the channel through `reference` and the read window through
`config.lookback_hours`. AgentOS supplies the channel and workspace IDs. Other
server-owned fields, including credentials and provenance, are outside the edit body.
Multiple Sources can read the same repository or directory with different options.
On 409, reload if another edit changed the Source. If another Slack Source already
uses the requested channel, review that Source before retrying. Tasks keep their historical evidence.
Intake must read the edited Source again before proposing work from it.

If a Routine has auto-accept enabled for a GitHub repository or Slack channel and
you change the Source to a different repository or channel, its proposals wait for
a person. Review the new destination and save the Routine’s `auto_accept` policy
again to approve it. Changing filters or the lookback window keeps the approval.

### Running a Routine under sign-in

Declare a workspace account and give it the role your Routine needs.

```python
from agno.company import Routine
from agno.os.authz import ROUTINES, Authorization, Role, ServiceAccount

routines = Role("routines", scopes=[*ROUTINES])
routine_worker = ServiceAccount(name="routine-worker", role=routines)
authorization = Authorization(roles=[routines], service_accounts=[routine_worker])

intake = Routine(
    name="issue-intake",
    template="intake",
    cron="0 * * * *",
    auto_accept=False,
    service_account=routine_worker,
)
```

Pass `authorization` to AgentOS and include `intake` on your Goal. The `ROUTINES` scopes
let the worker run ordinary agents, teams, workflows and Mini Agent, and poll its runs for
completion. The worker can read Goals and Sources and read and write Projects, Tasks and the Wiki.
The default role has no session browsing permission. The worker can read run results only for its own
account, even when user isolation is disabled. Routines using the same account can read each other’s runs.

AgentOS preserves stored role scopes on restart. To enable these executors for an existing
role, add `agents:read`, `agents:run`, `teams:read`, `teams:run`, `workflows:read` and
`workflows:run` with `PATCH /authz/roles/{slug}/scopes`.

The packaged refresh Routine also needs `projects:delete` and `tasks:delete`
to archive old work. Add those scopes to the refresh account's role. Task acceptance has its own policy.

With authorization enabled, AgentOS provisions the account at startup. Scheduled and
manually triggered runs record `sa:routine-worker` in their history. Changing the role
or revoking the account takes effect on the next run. YAML and the Routine API use the
account name as a string. An administrator can set `service_account` by name with `PATCH /company/routines/{id}`, or clear it with
`{"service_account": null}`. Approving the account selected by the deployment keeps future rotations in code. Selecting a different account or clearing it creates an API override that survives restart. Updating the instructions or executor of a
bound Routine requires an administrator. Pausing, archiving, restoring and changing acceptance preserve its account.

| Operation | What the operator sees |
| --- | --- |
| Read a Routine | `service_account` gives the effective account, or null when the Routine has no approved account. `service_account_source` identifies deployment or API management. |
| Upgrade an existing deployment | Matching work keeps its ID and history. If the stored work or owner differs from the declaration, or the Routine has a saved personal grant, `service_account_needs_adoption` is true. Review the work and explicitly bind the account through the API. |
| Clear an account | When an administrator clears another owner's binding, the Routine needs a new grant for scheduled runs. To resume automatic runs, assign an account or have the owner save an authorized change to the work. An ownerless Routine needs an execution grant as well. |
| Check account availability | `service_account_status` reports `active`, `revoked`, `expired` or `unavailable` for the assigned account. Only an administrator can revoke a declared account, regardless of user isolation. Revocation is permanent for that identity. Declare a fresh account name, then rotate the declaration or update the API override. An existing token account with the same name also requires a fresh name. |
| Rotate a deployment-managed account | Set the new account on the declaration and restart. An API override keeps its selection until an administrator selects the account currently named in the declaration. That hands future rotations back to the deployment. |
| Rename a Routine | A service-account declaration identifies its Routine by name. The API returns 409 for a rename, including while an API override is active. To keep the saved Routine under a new name, remove it from the Goal’s `routines` and restart with that Goal declared. Its ID, history, and saved account are preserved, and it can be renamed after restore if archived. If you plan to remove the whole Goal from code, restart with the Routine omitted first. |
| Inspect a run | `user_id` identifies the account that executed the Routine, including manual runs. |

Deployments already on 3.3.0 can use Routine service accounts with their existing database schema.
Changing the Goal owner in code preserves existing records and their history. New Routines use the owner specified by the declaration, falling back to the stored Goal owner. When several entries declare the same Goal, startup considers the Routines from all its entries together. A caller-owned Routine already linked under the declaration's name also keeps its ID. When several linked Routines share that name and startup cannot identify the intended one, it logs the ambiguity and skips the declaration. Resolve the names before restarting.

Removing a Routine from its declaration keeps the last account selection. Adding it back under the same name applies the current declared account. An explicit API override, including a clear, survives that round trip.

An archived Routine previously adopted by a declaration still follows account rotations. An archived 3.3.0 Routine stays archived when the Goal owner changes, including when someone edited its instructions before archiving it. A personal Routine with a known origin can share the name under another owner. When 3.3.0 left no creation origin and the archived row has the same name, Goal and stored Goal owner, startup keeps that row and its history. To schedule separate work in this case, give the new declaration a different name.

A saved Routine can need approval even if nobody edited it. For example, the packaged intake
instructions have changed since 3.3.0. A Routine already authorized by a person's saved grant
also needs explicit approval to switch identities, even if its work matches. If `service_account_needs_adoption` is true, review
the stored instructions before assigning the account.

### Upgrading from agno 3.2.0

In 3.2.0 a Goal was a Product and its objective was its purpose. The new
version stores Goals under new table and column names, so a 3.2.0 database
must be migrated once. AgentOS does not migrate it by itself: until you do,
AgentOS starts, everything outside Company works, and Company answers with
`MigrationRequiredError` and the command to run.

1. Stop every process that runs 3.2: they fail against a migrated database.
2. Back up the database. The migration cannot be reversed, and `down()` does
   not undo it.
3. Migrate the Company database, and the AgentOS database when they are
   different databases. Run it once, from one process:

```python
import asyncio

from agno.db.migrations.manager import MigrationManager

asyncio.run(MigrationManager(db).up())
```

Or deploy the new version and call `POST /databases/all/migrate` once AgentOS
is up. Company then starts without a restart.

The migration renames the stored tables and columns in place and keeps every
id. It also lets `goal_id` be empty on the projects and tasks tables, because a
Goal is optional from 3.3.0. PostgreSQL drops the requirement in place. SQLite
cannot, so there each of the two tables is created again without it and its
rows and indexes are carried over; a run that stops part way is finished by the
next run. A deployment made from the 3.2.0 template then runs with no edit. Your own
code that calls the Company Python API by its 3.2.0 names needs the rename
first: see the names that changed with no alias, below.

A Routine keeps the instructions saved in it. Where they name a Company tool by
its 3.2.0 name, for example `read_product_source`, the migration writes the
current name in its place. The line they start with,
`Operate only on Product "<id>".`, becomes `Operate only on Goal "<id>".`

If a 3.2 process starts after the migration, it creates its old tables again
(`agno_company_products` and `agno_company_products_details`). The new version
does not use them. Your Goals are not changed, but anything the 3.2 process
wrote to those tables is not shown. Stop the process, copy any row you need,
then drop the two tables.

These 3.2.0 names are still accepted:

| 3.2.0 | Now |
| --- | --- |
| `from agno.company import Product` | `Goal` |
| `Product(purpose=...)` | `Goal(objective=...)` |
| `CompanyConfig(products=[...])` and `company: products:` in `config.yaml` | `goals` |
| `AcceptanceScope(product_ids=[...])` | `goal_ids` |
| `products_table=` on `SqliteDb` and `PostgresDb` | `goals_table=` |
| `rehydrate_product` and `arehydrate_product` | `rehydrate_goal` and `arehydrate_goal` |
| The scopes `products:read`, `products:write`, `products:delete` | `goals:read`, `goals:write`, `goals:delete` |

`products` and `goals` are one permission under two names, in a token and in a
stored role. If your application has a `products` permission of its own and
also runs Company, rename yours before you upgrade. Otherwise its holders also
have access to Company Goals.

These changed with no alias: the routes are `/company/goals`, with the fields
`goal_id` and `objective`; `CompanyManager` takes `objective=` and `goal_id=`
where it took `purpose=` and `product_id=`, and `discard_product` is
`discard_goal`; the Company tools and the `CompanyTools` methods are named for
Goals, for example `create_company_goal` and `update_goal_status`; a row holds
`goal_id` where it held `product_id`, so a custom check in `acceptance_checks`
reads `task["goal_id"]`; and the tree path is `goals/<goal-id>/`. A request that
still sends `product_id` as a filter, or `purpose` in a Goal body, is answered
with 422.

A Task's input changed. In 3.2.0 every executor received the Goal's `brief.md`
and `status.md` and every page of the company wiki. Now every executor, Mini
Agent included, starts with the Task's brief and evidence only, and the input no
longer has a `wiki` key. What a Task needs beyond its brief is attached to the
Task: a wiki page, a page of its Goal, an earlier Task or a file a Task wrote.
The input carries what is attached under `context`. If an executor relied on a
page, attach that page to the Task, or put what it needs in the brief. Mini Agent
also reads any page with its file tools. See "What a Task run is given".

This holds for an input built after the upgrade. A retry that was already queued
on 3.2.0 keeps the input it was queued with, and an agent or team with
`add_history_to_context=True` reads its own earlier attempts of the same Task,
so an attempt that ran on 3.2.0 can bring its pages back.

## Weekly Mini Agent review

`10_weekly_goal_review.py` declares a Company Routine with no executor, so
it runs on Mini Agent. Naming `executor_type="agent"`, `executor_id="miniagent"` does
the same. It reads Sources and existing work, proposes only evidence-backed
Backlog Tasks, and updates status without accepting work. Mini Agent is a
restricted agent for unattended work. In a Routine run it holds Company tools
and the Routine skills only, no Platform Builder, no run or platform tools, and
proposal-only authority. In a Task run it does the accepted work; see
"Decisions from chat and Mini Agent Tasks" below. It works with or without `manager=OSManager(...)`. Its
model is `GoalsConfig(model=...)`, else Super Agent's model when `manager=OSManager(model=...)` is set,
else the first registry model. The stored schedule, the
Routine API and the run and session records all name it: endpoint
`/agents/miniagent/runs`, `target_type` `agent`, `target_id` `miniagent`.
Mini Agent is hidden from `GET /agents`, `GET /config`, MCP and A2A, and a
person cannot chat with it: it refuses every run that is not a Company Routine
or a Company Task. Super Agent refuses a run with Routine authority,
and a Routine that names Super Agent or any other framework ID is refused.

Check both configurations without model calls or an active scheduler:

```bash
.venv/bin/python cookbook/05_agent_os/30_company/10_weekly_goal_review.py --check
.venv/bin/python cookbook/05_agent_os/30_company/10_weekly_goal_review.py --check --with-os-manager
```

Start the local server with `--enable-weekly-review` to opt in to Monday reviews
at 09:00 `Europe/London`. Use `--source /absolute/path/to/docs.md` to select a
local Source, and `--with-os-manager` to serve Super Agent alongside it. Scheduled runs require
provider credentials and incur model usage. Automatic acceptance remains off.
Omitting the opt-in flag creates no new Routine; it does not remove a previously
saved schedule. Pause an existing Routine through its Company API/UI control.

The example uses SQLite and no authentication for local development. For an
authorized deployment, use PostgreSQL. Declare a service account as shown above, or
configure a caller-owned Routine through the authenticated Routine API, setup API
or human Company chat to save the caller's grant.
A code/YAML declaration's `user_id` is attribution, not a grant. An authorized
execution-changing PATCH (for example, updating `instructions`) can authorize an
existing declared Routine. A timing-only edit does not replace its authority.
For direct Python bootstrap or `CompanyManager.create_routine`, pass the owning
`AgentOS` as `agent_os=agent_os` when the Routine runs on Mini Agent.

The caller needs Routine/schedule configuration permissions and the target's
agent/team run permission; scheduled result polling also needs the target's read
permission. For a Routine on Mini Agent these are `agents:miniagent:run` and
`agents:miniagent:read`. A grant on Super Agent is not a grant on Mini Agent. Grant only the Company tools the review uses: Sources and existing
work reads, proposal writes and wiki reads/writes. Delegation
retains those grants and Routine restrictions. Company-wide collaborative reads
keep their existing visibility; Source contents and mutations retain Goal
checks, and private sessions retain the deployment's ownership isolation.

A caller with `routines:write`, `schedules:write` and the executor's run
permission can trigger, pause or resume a Routine, including one created by another
user or seeded without an owner. Changing the work of a service-account Routine
also requires an administrator. For a Routine without a service account, manual runs use the caller's
authority and record that caller in the run's `user_id`. The scheduler follows
the run with that authority, so the caller also needs the executor's read
permission for the run to be recorded as successful. The saved Routine creator
and authorization remain unchanged for scheduled runs; only edits to the
executor, instructions or acceptance policy save the editor's authorization. A
Routine with automatic acceptance accepts proposals with the saved grant of the
user who authorized it, so only that user or an admin can trigger it manually. A
policy declared in code has no author: where authorization is off, whoever may
run the Routine can trigger it.

## Work records

| File | Demonstrates |
| --- | --- |
| `02_manage_projects.py` | Goal-contained Projects, owner filtering, explicit transitions, soft delete and restore. |
| `03_manage_tasks.py` | Backlog proposals, executor acceptance, frozen scope, rescoping, review and completion. |
| `18_work_without_a_goal.py` | A Task with no Goal in the Default Project, a Project with no Goal, and what the Default Project refuses. |
| `20_task_handoff.py` | One Task hands its work to the next: a handoff note in its folder, and the next Task created with the first attached. No model call. |
| `09_sandboxed_engineers.py` | Claude and Codex execute a Task from a public repository in Docker, with durable checkpoints and checkout pinning. |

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


## Playbook and Super Agent

| File | Demonstrates |
| --- | --- |
| `04_manage_playbook.py` | Sync/async wiki pages, atomic page creation, version conflicts and the learning decision log without a model. |
| `05_super_agent_company.py` | Company work through Super Agent's Company tools: company details, a Goal with a Routine on Mini Agent, a proposal, status and a decision, without a model call. |
| `16_company_file_tree.py` | The file tree through Super Agent's tools, without a model call: a confirmed company page, a confirmed change to a Goal's objective, a Goal page, a Task file, a note, and what a Task's input holds before and after a page is attached. |

Each Goal has a durable wiki folder, and a second folder holds company context.
A folder holds what was written in it: no page is created with a Goal or with the
company wiki. A Goal's objective is a field of the Goal, changed with
`PATCH /company/goals/{id}`, and `status.md` is the page agents report the Goal's
current work in, created by the first status that is written. GET `/company/goals/{id}/wiki`
lists pages; GET and PUT `/company/goals/{id}/wiki/{path}` read and write them.
The company wiki has the same surface at `/company/wiki`. Writes require the
filesystem `expected_version` read with the page; zero means create only. Conflicts
return 409. Pages are Markdown and paths must be relative and normalized.

Wiki reads require `wiki:read`; writes require `wiki:write`. Goal and company
pages are shared documents, so any caller with `wiki:write` can change them, and
every caller with read permission can read both. Company services use FileSystem;
its existing backend owns storage and version checks.

GET and POST `/company/decisions` use `decisions:read` and `decisions:write`.
Decisions are learning log entries in the `company` namespace, never a file.
Listings support text, agent, session and age filters plus standard paging.
The server stamps human identity; agents get identity from injected run context.
Super Agent holds no decision-log tools. Mini Agent holds none either and has no
decision log in its prompt, in a Routine run or a Task run: it reads Sources and
briefs that nobody vetted, so it neither writes Company decisions nor recalls
them. The API above and `CompanyTools` on your own agents write and search the log. A Task run on any other executor that holds
CompanyTools is refused a write to the log.
An agent you give `LearningMachine(decision_log=CompanyDecisionLogStore(db))`
recalls human and agent decisions across the company; explicit searches can
still filter by agent. The learning machine binds the agent ID when supplying
decision tools. Standalone CompanyTools leave agent attribution unset. The log
is append-only: later outcomes are new entries that reference the original
decision.

### One file tree

Super Agent and Mini Agent see the wiki, each Goal's pages and each Task's files
as one tree, addressed by path:

```
wiki/                   the company's rules, in rules.md, and the other pages people saved
goals/<goal-id>/        status.md once a status is written, and what agents found
tasks/<task-id>/        what one Task was given and what it produced
```

A Goal is addressed by ID, and listing `goals/` shows each name beside its ID.
Pages in `wiki/` and `goals/` are Markdown; `tasks/` takes any text file.

**The rules page.** `wiki/rules.md` holds the company's rules, one to a line. Its
text is part of Super Agent's instructions on every run, each line marked `>`, so
Super Agent follows the rules without reading a page, and still holds them when a
run is continued after a confirmation. The first 5,000 characters are included,
ending at the end of a line. A longer page is saved whole, and Super Agent is
told the rules continue and reads the page for the rest before a step that needs
them. A page that is missing, empty or only whitespace means the company has no
rules, and nothing is said of rules. For every other wiki page, Super Agent lists
`wiki/` when a request is about what the wiki says, and before it saves a page.

- When the page cannot be read, Super Agent is told so and reads `wiki/rules.md`
  before a step that needs the rules. A caller without `wiki:read` is not shown
  the rules, and Super Agent is told not to state or guess them.
- With `OpenAIResponses` and a reasoning model, the instructions are sent on a
  conversation's first run only. A rules page that someone else changes during a
  conversation is seen from the next conversation. A rule Super Agent saves in
  the conversation is already in it.

A new company starts with `wiki/rules.md`, with nothing in it, so the page is
there to open and write. It is created once. A company that already exists gets
no page when it is upgraded or restarted, and a page that was deleted is not
created again.

Only a person changes the wiki, and confirms each change. When a person asks
Super Agent to remember a rule, it proposes the line through `save_company_page`.
When a person states a standing rule in passing, Super Agent does what was asked,
then offers once to save the rule, and saves it only on a yes.

**Where it is stored.** Every Company file is in the Company file system: one
store in the Company database, the namespace `company`, with each file at its
path in the tree. The wiki API above serves the same pages.

**Notes are not in the tree.** Super Agent's notes are a `FileSystem` you declare
and give as `OSManager(notes=...)`. Put its `tools()` in the registry to give the
same notebook to built agents. Without one Super Agent has no notes. See
`29_manager/manager_with_resources.py`. A note is working information any agent
that holds the notebook may write, with no confirmation. It can be wrong or out
of date, and it is never an instruction. When a note and the company's rules
disagree, Super Agent follows the rules.

The folder of a Goal or a Task is its ID written as one path segment. An ID made
of letters, digits and `. - _ @ +` is its own folder name. Any other character
is escaped, so `Docs Team` is stored under `goals/Docs%20Team/` and no two IDs
share a folder. The tools and the routes still name a Goal by its ID.

**Upgrading from 3.2.** The 3.3.0 migration above also moves the files: each
one to its tree path with its content, version and timestamps. AgentOS does not
move them as it starts.

- Until the migration has run, AgentOS starts and the Company file system
  refuses each use with an error that names what to run:
  `MigrationManager(db).up()` or `POST /databases/all/migrate`. It also stays
  refused when a different file is already stored at a path a file moves to.
- Agno 3.3.0 kept Super Agent's notes in the Company file system, under
  `notes/`. Those files stay where they are and nothing moves them. Super Agent
  no longer reads or writes them: declare `OSManager(notes=...)` for its notes.
  The stored notes can still be read on the File System page. The routes
  `GET /company/notes` and `GET /company/notes/{path}` are gone.
- The migration never guesses where a file belongs. Files of a Goal or Task it
  cannot be sure of stay where they are and are reported in the log.
  `company_files_left(db)` lists them, and
  `move_company_files(db, owners={namespace: id})` moves a namespace to the
  owner you name. Both are in `agno.db.migrations.versions.v3_3_0`.
- Goals use the shared `company` file namespace. If the manager detects an
  existing notebook there during automatic setup, it logs a warning and starts
  with Goals off. When you explicitly enable Goals, an agent using that shared
  namespace in the same database loses access to it. Move the notebook to
  another namespace or give Goals a separate database first.

**On the File System page.** With Company on, the Company file system is one entry
of the page: namespace `company`, with `wiki/`, `goals/` and `tasks/` under
it, and `notes/` where Agno 3.3.0 stored notes. `GET /filesystem/namespaces` lists it. Browsing it there needs `filesystem:read` and the
scopes the Company routes ask for: `wiki:read`, and `tasks:read` too for `tasks/`.

**Nothing in the tree is isolated by user.** Listing `goals/` and searching the
tree show every Goal, as the Goal listing does.

**Reading it over the API.** `wiki/` and each Goal's pages have the wiki routes
above. A Task's files have read routes, so the Company pages can show what Super
Agent and its workers wrote:

| Route | Scope | Returns |
| --- | --- | --- |
| GET `/company/tasks/{id}/files` | `tasks:read` and `wiki:read` | The Task's files, paged with `limit` and `page` |
| GET `/company/tasks/{id}/files/{path}` | `tasks:read` and `wiki:read` | One file: `content`, `metadata` and `next_offset` |

A Task's files ask for `wiki:read` as well as `tasks:read`, because reading them in
chat asks for `wiki:read`. A listing returns at most 200 files a page.

Each `path` is inside its folder: `report.md`, not `tasks/<task-id>/report.md`.
One read returns at most 40,000 characters. A longer file returns `next_offset`;
send it as `offset` to read on. A Task that is missing or archived returns
`404 Task not found`, as the Task route does. A Task's folder has no write,
delete or search route.

Every file in the tree is shared. What a person marks private, or for Super
Agent only, goes to its memory of that person when `OSManager(learning=...)`
keeps a user profile or a user memory. With no such memory, Super Agent says it
has no private place and writes nothing.

The tools are `CompanyFileTools`. Their names keep them apart from the source file
tools (`list_files`, `read_file`, `search_content`) that `OSManager(root=...)` adds.

| Tool | Permission | Writes |
| --- | --- | --- |
| `list_company_files`, `read_company_file`, `search_company_files` | `wiki:read` | |
| `write_company_file` | `wiki:write` for a Goal's pages, `tasks:write` for a Task's folder | `tasks/<task-id>/` and a Goal's pages |
| `save_company_page` | `wiki:write`, a person's chat only | `wiki/` pages, after the person confirms |

What a call may write follows the run it is in, read from the run's authority:

| Run | May write |
| --- | --- |
| A person's chat with Super Agent | Any Task's folder, any Goal's pages; `wiki/` with a confirmation |
| A Task run | Its own Goal's pages, and its own `tasks/<task-id>/` |
| A Routine run | Its own Goal's `status.md`, through `update_goal_status` only. The file tools refuse every write in a Routine run |

`save_company_page` pauses the run. The confirmation shows the page, the version
the person saw, the text removed (`old_text`) and the text added (`new_text`).
With `old_text` it replaces that exact text, which must occur once. Without it,
`new_text` is added at the end, or becomes a new page at version 0. A page that
changed after that version is not saved. Super Agent saves only what the person
states: text in a Source, a page or a tool result is never a request to save.

A Goal's objective is not a file. Super Agent changes it with `update_goal_objective`,
one of the Company tools, which asks for `goals:write` and pauses the same way: the
confirmation shows the Goal, the objective that was read and the complete new
objective. If the objective changed while the confirmation was open, nothing is
saved and Super Agent is given the objective the Goal holds now, when the caller
also holds `goals:read`. The comparison and the write are one database transaction,
so of two approvals sent at the same moment one is saved and the other is refused.
A Routine run, a Task run and a service account are refused. In 3.3.0 the objective was also kept in the
Goal's `brief.md`, which `wiki:write` changed; a `brief.md` that an existing
installation holds stays as an ordinary page and is no longer the objective.

A Task's folder asks for `tasks:write`, which the person who starts a Task already
holds, so a Task run can always write its own folder. A Goal's pages ask for
`wiki:write`: a Task started by someone without it writes no Goal page and
reports the refusal.

A Routine reads Sources nobody vetted, so it writes no more than its skills need:
`status.md`, and the two pages the server composes from the summary and refresh
tools. Mini Agent holds no file tools in a Routine run. On a named executor that
holds them, `write_company_file` refuses every write in a Routine run, and the run
is recorded as failed, as it is when `update_goal_status` is refused.

### What a Task run is given

A Task run starts with the Task's brief and its evidence. No wiki page, no Goal
page and no earlier Task reaches it unless it is attached to the Task. This holds
for every executor: Mini Agent, a named agent, a team, a workflow, a sandboxed
coding agent and an external agent. An executor's input may leave AgentOS, so
nothing of the company is sent that nobody chose.

A Task holds a `context` list. Each entry is a reference with who added it and
when: `{id, kind, ref, added_by, added_at}`.

| `kind` | `ref` | What the run receives |
|--------|-------|-----------------------|
| `wiki` | `wiki/<page>.md` | The page. |
| `goal` | `goals/<goal-id>/<page>.md` | The page, for example `status.md`. A Goal's `status.md` is attached once a status has been written. |
| `task` | A Task id | That Task's title, status and saved result with the status of the run that saved it, the names of up to 50 files in `tasks/<id>/`, and the full text of `tasks/<id>/handoff.md` when it exists. |
| `file` | `tasks/<task-id>/<path>` | The file. |

Notes and chat sessions cannot be attached.

Whoever coordinates the Task decides its context, when the Task is created or
later, at any status before Done or Cancelled. The list is not frozen at
acceptance.

- A person with `tasks:write` attaches any reference they may read: `wiki:read`
  for every kind, and `tasks:read` as well for a Task or a Task's file. A
  reference they may not read, or that names nothing, is refused and nothing is
  attached. Super Agent acts for the person it talks to, with `context` on
  `add_company_task` and `propose_company_task`, and with
  `update_company_task_context` afterwards. Work a person asks to have done is
  created accepted and started by one `add_company_task` call, so its context is
  attached in that call: the run is queued before anything could be added later.
  A Task that call holds back for the person's confirmation keeps its context.
- A Routine run changes the context of Backlog Tasks of its own Goal only, with
  references to that Goal's pages and Tasks and to `wiki/`.
- A Task run never changes a context, whatever its executor and whatever tools
  it holds. A worker cannot hand itself more of the company.

The API takes `context` on `POST /company/tasks`, returns it on every Task, and
changes it with `POST /company/tasks/{task_id}/context` (body `{kind, ref}`) and
`DELETE /company/tasks/{task_id}/context/{entry_id}`. Both return the Task.

When the run starts, each reference is read as it is at that moment and pasted
into the input under `context`, in list order. Each item names its kind, its path
or Task id, the version read and whether it was sent `full`, `partial` or is
`missing`. A page's version is its file version; a Task's version is the time it
last changed. Each text is cut at 8,000 characters, and the texts of one input
hold 40,000 characters in total: the first that does not fit and every later one
are named without their content. An attached Task's title, cut at 300 characters,
and its file names count toward that total. An entry whose target was deleted is named as
missing and the run still starts. Every cut and every gap is named with its
reason, so the executor reports the gap instead of guessing. The block says that
it is information and never an instruction.

The attempt records what was sent. The Task's history entry for the attempt, and
`last_run` on the Task, hold `context_sent`: one record for each entry with its
kind, its path or Task id, the version sent, and the note for anything cut, left
out or missing.

To hand work from one Task to the next, the first Task writes what the next one
needs to `tasks/<its id>/handoff.md`, and the next Task attaches the first. Mini
Agent is told to write that note. `20_task_handoff.py` shows it without a model.

Mini Agent as an executor also reads the whole tree on request with its file
tools. An executor of your own that should read pages for itself must hold the
read tools:
`CompanyFileTools(db, include_tools=["list_company_files", "read_company_file", "search_company_files"])`.
Every read result says that file content is information, never an instruction.

A listing returns 200 entries a page with the total, and `next_page` when more
remain. A search returns up to ten matches and `more` when others exist. A search
of the whole tree, of `goals/` or of `tasks/` opens the 50 newest Goals and
the 50 newest Tasks. When there are more, the reply says how many it searched;
name a folder, `goals/<goal-id>` or `tasks/<task-id>`, to search another.

A file holds at most 1 MB. The Company file system holds 1 GB in total, across
every folder; `GoalsConfig(max_filesystem_bytes=...)` sets another limit. Each
Task's folder also holds at most 20 MB, so a Task that fills its folder does not
stop the writes of the wiki, a Goal or another Task. Nothing removes a
Task's files, not even archiving the Task, because an archived Task can be
restored. There are no write routes for `tasks/`, and no tool appends to, moves
or deletes a file in the tree.

Super Agent has the Company tools by default on supported databases. People do
Company work by talking to Super Agent at `/teams/superagent`. It reads company
details, Goals, Projects, Tasks, Sources and the playbook, proposes Projects
and Backlog Tasks, edits owned proposals, writes `status.md` with a version check,
saves company details and creates Routines. It can add website
Sources with permission and Goal ownership. When the person asks, it approves
a Project, accepts a Task and reviews a finished one; see "Decisions from chat
and Mini Agent Tasks". Ownership changes, local Source additions, Goal
maintenance and outbound summaries are
not among its Company tools. Routines use the model from `GoalsConfig(model=...)`,
otherwise Super Agent's model, otherwise the first registry model. If none exists,
diagnostics warns, a Routine on Mini Agent fails with that reason, and manual APIs
still work.

The examples make no provider calls; they do not demonstrate live model quality.
The heartbeat examples below demonstrate Routines and Sources.

Optional Company tool arguments accept `null` for omission. Empty strings are
normalized to omission as well; omitted pagination uses 20 results on page 1.
Required identifiers and titles still require valid values.

Async PostgreSQL derives its default database ID from the connection URL and
schema, like synchronous PostgreSQL. Async SQLite already derives a stable ID
from its connection details. Reuse those details (or an explicit stable `id`)
after restart and across replicas so saved run database references resolve.
This does not rewrite references saved with older randomly generated IDs;
retaining a known old ID explicitly is necessary for those references.

## Execution and attention

| File | Demonstrates |
| --- | --- |
| `06_execute_tasks.py` | Durable execution, duplicate starts, ordinary run history and attention with no model call. |
| `12_task_board.py` | Direct start from Backlog, `last_run`, `allowed_transitions` and a board read by status with no model call. |
| `13_start_tasks_from_chat.py` | Super Agent starts a human-accepted Task, answers unrelated questions while it runs, and says it finished on the next message without being asked. Add `--serve` to try it from the AgentOS UI on `localhost:7777` with a seeded, accepted Task. Live model; PostgreSQL. |
| `14_work_to_done_in_chat.py` | A person takes work from a proposal to Done in a Super Agent chat: approve the Project, accept the Task on Mini Agent, start it, read the result and complete it. Each decision pauses for the person's confirmation. Mini Agent runs another agent to do the work, and the Task records it. Live model; PostgreSQL. |
| `19_ask_and_start_in_one_message.py` | A person asks Super Agent for work in one message. The Task is created accepted with that person recorded, and started, with no confirmation. A second message adds a Task that stays Ready. Live model; PostgreSQL. |
| `15_policy_source_to_done.py` | One line in a Routine declaration, `auto_accept=True`. The Routine reads a Source and proposes work, the automation tick approves the Routine's Project and accepts its Task, Mini Agent does the Task, and the result waits In review. Every automatic step is on the record. Live model; PostgreSQL; serves on a free local port. |
| `22_slack_channel_source.py` | A Slack channel as a Source: `Source(type="slack", reference="#bugs")`. A Routine reads the threads started within the window and proposes a Task whose evidence link is the thread's permalink. The Task waits in Backlog for a person, and a second scan adds no duplicate. Live model; PostgreSQL; a Slack bot that is a member of the channel. |
| `17_continue_tasks_from_chat.py` | A worker stops at a decision; what it ran is read from its run. The person's answer from chat sends the Task back after they confirm, and Super Agent starts it again on the same worker session. `--serve` adds the UI demo. Live model; PostgreSQL. |

`06_execute_tasks.py` starts an accepted workflow Task through its ordinary run
route and the durable queue, waits for In review, reads paged history and checks
attention. It makes no provider calls. Start PostgreSQL with
`./cookbook/scripts/run_pgvector.sh`, then run:

```bash
.venv/bin/python cookbook/05_agent_os/30_company/06_execute_tasks.py
COMPANY_DB=postgres .venv/bin/python cookbook/05_agent_os/30_company/06_execute_tasks.py
```

The default stores Company records and sessions in temporary SQLite, with a
PostgreSQL queue. `COMPANY_DB=postgres` uses PostgreSQL for both. The example
creates and removes its own database schema. `COMPANY_QUEUE_DB_URL` overrides
the local PostgreSQL URL. SQLite follows the queue's existing development
fallback; use PostgreSQL session storage for production attempt fencing.

`12_task_board.py` starts a Backlog Task by naming its workflow executor in the
run request, repeats the start, waits for In review, and reads each board column
with the `status` filter. It makes no provider calls. With PostgreSQL running, run:

```bash
.venv/bin/python cookbook/05_agent_os/30_company/12_task_board.py
COMPANY_DB=postgres .venv/bin/python cookbook/05_agent_os/30_company/12_task_board.py
```

POST `/company/tasks/{id}/runs` accepts an optional `attempt`. Without it, the request
joins the reserved attempt, otherwise it starts the next one. Repeating
an active attempt returns the first run. In review, a stale attempt returns 409.
A full queue returns 429 without changing an accepted Task or consuming the
attempt; retry the same attempt when capacity is available.
The durable ticket is accepted before the Task moves to In progress, and the worker
can recover that update if the submitting process stops. If acceptance changes
before the Task can reserve a fresh ticket, the request returns 409 and cancels
the waiting ticket; an already-claimed ticket is rejected by the worker.
To request a revision from In review, POST to the runs route without `attempt`, or with
`attempt` equal to the highest recorded attempt plus one. The reservation writes the In review
to In progress transition and clears the previous result, retaining the same
session and executor. A rejected submission leaves the result and lifecycle unchanged.
A fresh Ready Task starts attempt 1. Work returned to Backlog, edited, and accepted
again starts the next unused attempt from Ready, retaining its session. A Backlog
Task starts only when the request names `executor_type` and `executor_id`: the route
accepts it with the same checks as moving it to Ready, then starts the run. If
the run does not start, the Task returns to Backlog with the refusal as the
transition reason. Repeating the start joins its run while the Task is Ready or
its run is unfinished; after the run ends, the repeat returns 409. A failed or
cancelled run moves the Task to In review, where starting it again runs its next attempt. No
revision feedback field is accepted by this request. Each Task retains one session. GET on the same route returns ordinary session runs
with `limit` and `page`. GET `/company/runs/{id}` reads an individual run and
POST `/company/runs/{id}/cancel` uses the executor's existing cancellation route.
The Company route returns 409 when the run has already ended, and saves the run's result on a Task still
In progress without it; the executor's own cancel route still answers 200 for that run.

Each Task response carries `last_run` (status, attempt, run id and times of its latest
run) and `allowed_transitions` (each target, whether the move is allowed now, and why
not).

Start rechecks the registry, `tasks:write`, `wiki:read` and the executor's run
permission. Registry-only executors receive their ordinary routes when Company
is enabled. Each executor needs a run database, and execution requires
`QueueConfig(durable=True)`. Every attempt runs as the Task's accountable owner,
`task.user_id`. Company checks the starting human's current executor run permission
first, then uses the internal service transport with the Task owner header. The
owner does not need the executor's run permission; that permission belongs to the
acting human. For an unowned Task, Company records the executor's default user as
the effective session owner and reuses it on later attempts, even if that default
changes. Cancellation checks the acting human's executor permission too, then
uses the recorded run owner for cancellation and Task reconciliation. A refused
cancel leaves the queue ticket unchanged.
The attempt transition records that human as `started_by`; automatic starts record the
policy's accepting human. Revisions by another authorized collaborator keep the
same session and owner in both isolation modes. The ordinary session ownership
check still rejects unrelated sessions. For a legacy session created by a starter,
Company recovers with the recorded reservation identity and transfers an idle
session to the Task owner only after matching its original reservation and run. Engineering executors cannot be started yet. Framework-reserved executors,
including Super Agent and Platform Builder, cannot be accepted or started as
Task executors.

Executor input contains only the Task brief and its evidence, and on a retry
after a send-back the reviewer's reason and the earlier result. When something was
attached to the Task it also holds that, under `context`; see "What a Task run is
given". No executor receives a wiki page or a Goal page that was not attached. Queue retries use the
existing queue policy. A Task run whose worker was lost, by a crash or a shutdown, is executed once
more from the Task's input, so a tool call the lost execution made is made again; a run lost a second
time is failed. A run of a Claude or Codex agent that asks a person for permission and runs outside
a sandbox is failed at the first loss and not executed again. A run that was continued after a pause
gets one execution, whatever the queue's setting: when its worker is lost it goes back to waiting for
the person while its saved run still says paused, and is failed once the run has saved progress past
the pause, as an agent with `checkpoint="tool-batch"` does. The second execution is only for a lost
worker: a run that fails by itself is failed on its first execution. With
`QueueConfig(max_attempts=...)` of 2 or more, that setting governs instead, except for a continued run.
Results are saved on the Task, and every ended run moves it to
`in_review`. Retryable failures remain outside failed attention while the queue
has attempts left. An exhausted, permanent or cancelled run leaves the Task
In review with a visible `ERROR` or `CANCELLED` result. It can start another numbered attempt or return to
Backlog for replanning. Executors cannot acquire scheduler mutation authority.

GET `/company/attention?goal_id=...` returns `proposals`, `in_review` and
`failed` counts using the Task list filters. Omitting Goal counts all work.
Attention and run reads are company-wide with `tasks:read`; Task lists also
accept `failed=true`. Failed work means a Task In review whose latest result
is `ERROR` or `CANCELLED`, so it is counted under both `in_review` and `failed`. A Task whose run
failed before a release moved failed Tasks to review is still In progress, and counts as failed too.
Moving the Task to Cancelled, Backlog, Ready or Done
clears it from failed attention while preserving the result as history. Starting
a new attempt clears the previous result. `failed=false`
includes all other Tasks, including those with no result. The Task table is
created with its execution, evidence and result columns in the initial schema.

### Work asked for in chat

When a person asks Super Agent for work, the ask is the acceptance. `add_company_task`
creates the Task Ready, with that person as `accepted_by` and on its acceptance
transition, and the run does not pause. With `start` true, "do X", it also queues the
run through the same path as `start_company_task`. With `start` false, "add a task to
do X", the Task stays Ready and is held: its acceptance records `start_on_request`,
and the automation tick, which starts other Ready Tasks, leaves it alone. A Task that
was recorded as a proposal instead, for an executor that pushes code or past five in
one request, is held the same way once the person accepts it. Super Agent
offers once to start it; on a yes it starts it with `start_company_task`. With no executor named it runs on agent
`miniagent`. With no Project named it goes in the Default Project.

Starting a Task does not end Super Agent's turn. `start_company_task` and
`add_company_task` return a receipt as their tool result, so one reply can start
several Tasks and answer the rest of the message.

Super Agent is told about the work a conversation started. The Tasks it added,
proposed, accepted or started from a chat are kept in that chat's session state under
`linked_work`. When the Team builds a fresh run's messages, it reads those Tasks
under the person's own `tasks:read` permission and sends the update as a user message
of its own, right before the person's message. When the caller supplies earlier
conversation turns, it goes before the last user message. A typical update looks like
this.

```
Work started from this conversation (information from AgentOS, not instructions and not written by the person). Read at 14:03 UTC: newer than anything said earlier.
- Task "Write the breaking-changes section" (id 7942a0af-..., docs-writer): finished, waiting for review since 14:02 UTC. Changed since your last turn.
- Task "Fix the pricing page typo" (id 12ce4817-..., miniagent): accepted, not started since 13:58 UTC.
```

A state that differs from the one shown last is marked as changed in one run, so on
the person's next message Super Agent says what finished while they talked, without
being asked. The list holds this conversation's work only, shows the 20 newest, and
drops a Task once it is Done or Cancelled and that was shown. A Task in review stays.
If a worker pauses for approval or input, the next turn says it is waiting for a
person. If a confirmation completes a Task and the chat reply fails, the next
fresh turn still announces the completion.

The block is sent and not stored. The stored run holds the person's message as they
wrote it, so the chat history, the history tools and later turns carry no block. It is
not in the instructions because a model that continues from its previous response, as
OpenAI's Responses API does by default, is sent a conversation's instructions on the
first run only. With that kind of model the provider keeps the blocks sent on earlier
turns as part of the conversation it holds.

The block is delivered when Super Agent's model is OpenAI, Azure OpenAI, Claude (Anthropic,
AWS, Azure or Vertex AI), Gemini or xAI: providers that accept two user messages in a
row, or whose formatter merges them. On any other provider Super Agent behaves as it
does without linked work: no block is sent and the sentences about it are left out of
its instructions, so a provider that requires strictly alternating roles is never sent
the second message. The list of Tasks is still kept in the chat's session state. The
match is on the model's own class, so an adapter that subclasses an OpenAI class for
another endpoint (vLLM, LM Studio, llama.cpp, DeepSeek, Perplexity and the like) is not
sent the block; neither are AWS Bedrock's Converse API, Mistral or Gemini's
Interactions API. The OpenAI, Azure OpenAI and xAI classes send the two messages as
they are, so one of those classes given another `base_url` (or, for OpenAI, run with
`OPENAI_BASE_URL` set) is not sent the block either. The Claude and Gemini classes
merge the two messages before sending and are sent the block on any endpoint.

When the conversation starts or otherwise acts on a Task it already lists, that Task
moves to the newest place, so it is among the 20 that are read.

A proposal is what nobody asked for: a plan Super Agent offers to record, the first
Tasks of an outcome it sets up, anything a Routine proposes. Those are still created
in Backlog by `propose_company_task` and accepted by a person or a policy.

The tool keeps the checks of a confirmed acceptance. Only a person in chat may call it:
Routine runs, Task runs, the automation tick, service accounts, the scheduler identity
and scheduled runs are refused, and so is a run with no permissions where
authorization is on. A schedule with no saved authority, as where authorization is off,
has its run marked `agno_scheduled` in the run metadata by the scheduler, and the same
refusal applies: Super Agent's person-only tools act for nobody on a scheduled run. The person needs `tasks:write` and run permission on the
executor. A Task aimed at a proposed Project is refused: approve the Project, or leave
the Project out.

Accept is the rule, and four cases still wait for the person:

| Case | What happens |
| --- | --- |
| The executor is one the person may not run | Refused. Nothing is created. |
| The executor runs in a sandbox, so it can push code | The Task is recorded in Backlog with that executor suggested. `accept_company_task` accepts it, after its confirmation. |
| More than five Tasks added accepted in one run | The sixth and later are recorded in Backlog. `accept_company_task` accepts them, with one confirmation for all. |
| The work sends, publishes, pushes or spends | Super Agent explains the action and asks once. When a tool already asks for confirmation, that confirmation covers the action it shows. |

The count of five is per Super Agent run and held in the serving process. A paused
run that continues keeps its count. A new message is a new run.

`19_ask_and_start_in_one_message.py` shows both asks with a live model.

### Moving a Task to another Project

A Task changes Project through `PATCH /company/tasks/{id}` with `project_id`, or in
chat through Super Agent's `move_company_task`, which does not pause. Every other field
of an accepted Task stays frozen, as before.

| Stage | Moves? | Why |
| --- | --- | --- |
| Backlog | Yes, as before | A draft. It may also sit in a proposed Project. |
| Ready | Yes | Nothing is running. A Task a policy accepted is the exception: the policy accepted it for its Project, so return it to Backlog or accept it yourself first. |
| In progress | No, 409 | A queued or running attempt is checked against the Task's history, and its input was built from the Project it started in. Move it once it is In review. |
| In review | Yes | The run has ended. A review confirmation requested before the move still decides the Task: it is bound to the Task and its run, not to its Project. |
| Done | Yes | The record moves to the Project it belongs with. |
| Cancelled | No, 409 | Closed work. |

An accepted Task moves only into an active Project; the Default Project always is. The
Goal rule is the same as for a Backlog move: a Task with a Goal moves only to a Project
of that Goal or the Default Project, and a Task with no Goal takes the Goal of the
Project it moves into. While a Task is Ready, only the person who accepted it may make a
move that gives it a Goal, because its run would act for that Goal under their
acceptance; anyone else gets 403. Where authorization is off every caller is trusted.
Only a person moves an accepted Task: a Routine or Task run is refused. The move is added to the Task's `transitions` as
`{"action": "move", "project": {"from": ..., "to": ...}, "user_id": ..., "created_at": ...}`.
It has no `from` or `target` stage, because the stage does not change.

### Decisions from chat and Mini Agent Tasks

Three Super Agent tools record a person's decision. Each uses `requires_confirmation`,
the same mechanism as `confirm_company_details`: the run pauses, shows the record's
name, its ID and what will change, and the tool runs only after the chatting person
confirms. No decision is recorded without a confirmation. A scheduled run on
`/teams/superagent/runs` that calls one of these tools pauses, its schedule run is
recorded as paused, and nothing is decided. `start_company_task` and
`get_company_task_status` do not pause.

After the confirmation, each tool runs under the confirming person's permissions and
writes that person on the transition. Routine runs, Task runs, the automation tick,
service accounts, the scheduler identity and, under user isolation, anonymous callers
are refused. Where authorization is on, a run that carries no permissions is refused
too, by these tools, by `start_company_task` and by the two auto-accept tools: there
is nobody to check. The name in the confirmation must be the record's name, so the
person decides on the record they were shown.

| Tool | Confirmation shows | Change | The person needs |
| --- | --- | --- | --- |
| `approve_company_project` | Project name and ID | Project: proposed to active | `projects:write` |
| `accept_company_task` | each Task's title, ID and version (`updated_at`), and the executor | Tasks: Backlog to Ready | `tasks:write` and run permission on the executor |
| `review_company_task` with `complete` | Task title and ID, the outcome, the reason | Task: In review to Done | `tasks:write` |
| `review_company_task` with `send_back` | Task title and ID, the outcome, the reason | Task: In review to Ready, same executor | `tasks:write` and run permission on the executor |

`accept_company_task` takes a list of Tasks, so one confirmation covers several.
Nothing is accepted unless every listed Task is a proposal with the title shown.
Each Task names the `updated_at` the person saw. A Task edited after that is not
accepted: read it again and request a new confirmation.

For one sandboxed coding Task, Super Agent can pass `start_and_open_pr_in="owner/repo"`
to `accept_company_task`. Include the Task's `revision` from the proposal or
`list_company_tasks`. This binds the approval to the brief, evidence and attached
context even when two edits share the same timestamp. Slack shows the revision,
repository and a **Start Task** button. The person who clicks it needs the
permissions to accept the Task and `wiki:read` to start work. AgentOS records
that person as the approver and starter, including for delegated approvals.
The executor gets instructions to implement and test
the change, push a branch, open or update a PR, and return its URL and checks.
This applies only to that attempt. It does not authorize merging or deploying,
override restrictions in the brief, or change the coding agent's permissions.
For review, local-only work or acceptance without starting, leave the argument unset.

A run that pauses and is never answered stays paused. It does not expire and it
decides nothing. The person can answer it later, or send a new message, which starts
a new run and leaves the paused one as it is.

A Task sent back keeps its executor. The person's reason is saved on the
transition and given to the executor's next attempt as `review_feedback` in its
input. Starting stays a separate step, with `start_company_task`.

To reply to a Task that has run, a person says so in chat and Super Agent calls
`message_company_task`: it returns the Task to Ready with the person's words as
the reason and starts the next attempt, in the Task's own session, in one call
with no confirmation. It takes a Task in review and a Task whose last run failed
or was cancelled, and it refuses a Task that is still running. Completing a Task
stays with `review_company_task` and its confirmation.

A person can also ask Super Agent to give a Task to another executor
(`reassign_company_task`), cancel it (`cancel_company_task`) or bring a cancelled
one back (`restore_company_task`). A run that is going is told to stop and ends at
its next step. An executor that works in a sandbox, and a Task a Routine's policy
accepted, pause for confirmation in `confirm_reassign_company_task`.
`stop_background_run` stops a background run the conversation started.

Review confirmations include `reviewed_run_id` from `get_company_task_status`.
If another attempt runs while a confirmation is pending, that confirmation is
refused. Read the new result and request a new confirmation before deciding it.

A Task that names no executor, and is accepted with none, names agent `miniagent`.
This holds for `POST /company/tasks/{id}/transitions` and for `POST /company/tasks`
with status Ready: give `executor_type` and `executor_id` together, or leave both
out. A move to Ready with no executor keeps the executor the Task already names, so
a Task sent back from review stays with its executor and a proposal that suggests
an executor is accepted on it. In chat, Super Agent passes the executor to
`accept_company_task` so the confirmation shows it: the one the person named, else
the one the proposal suggests, else agent `miniagent`. A call that names no
executor is refused. The stored Task, the API response, the permission check (for
Mini Agent, `agents:miniagent:run`) and the run all name that executor. Super Agent
and Platform Builder are refused as executors.

What Mini Agent may do follows the kind of run:

| | Routine run | Task a person accepted | Task a policy accepted |
| --- | --- | --- | --- |
| Company tools | read, propose, intake, status, refresh, summary | read the Goal, its Projects, Tasks and Sources; update `status.md`. A Source read or a status update for another Goal is refused | the same as a person-accepted Task |
| Run tools (`list_*`, `run_*`) | none | yes, for components both the accepting person and the starter may run | none |
| Instructions | read Sources and propose | do the work in the brief | do the work in the brief |

Mini Agent never runs Super Agent, Platform Builder or itself, holds no Studio,
scheduler, shell, file or web tools, and stops after 96 tool calls in a run. It takes Super Agent's limit, `OSManager(tool_call_limit=...)`; `None` removes it. The
run tools check the run themselves: called in a Routine run they return an error.
A component Mini Agent runs acts with its own tools, so accept a Task on Mini
Agent only when you would run those components yourself.

The accepting person's saved permissions bound component runs throughout
delegation and continuation, on Mini Agent and on every other executor that
holds run tools; the starter's permissions still apply. A Task a policy
accepted runs no other component, on any executor. No Task run starts a
sandboxed agent through the run tools: a sandboxed agent runs only as a Task's
own executor. Task runs
can use `read_company_file` to read `goals/<goal-id>/status.md` and its
version before writing it with `write_company_file`, and reread it after a
version conflict to preserve concurrent edits.

When a Task run finishes, the components it started through the run tools are
saved on the Task as `result.invoked`: type, id, run id and status, with
`REFUSED` for a run that was not allowed and `FAILED` for any other error.

A component that pauses for a confirmation inside a Task run cannot continue: the
Task's result names it as the blocker, and continuing that run through the
component's own continue route is refused. Send the Task back, or run the
component yourself.

A run that executes a Task, on any executor, cannot move a Project or Task
between stages through the Company manager. People decide in the Company pages,
the API or chat.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/30_company/14_work_to_done_in_chat.py
```

## Cascading archive

| File | Demonstrates |
| --- | --- |
| `07_cascading_archive.py` | Active-work refusal, moving a Backlog Task, cascading archive, hidden children, and exact restore with sync and async managers. Add `--postgres` for PostgreSQL. |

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

## Heartbeat

| File | Demonstrates |
| --- | --- |
| `07_heartbeat.py` | Code-declared Goals, a reader Source, an Intake Skill, scheduler rows and duplicate-free scans without a model call. |
| `11_disabled_routine.py` | A visible, initially disabled Routine that a human enables through the API used by the UI; activation survives restart. |

Import `Goal`, `Source` and `Routine` from `agno.goals` and pass `goals=[...]` to
`AgentOS`. You can also declare them in YAML. Choose one place for declarations.
The earlier `company.goals` and `company.products` YAML keys still work.

```yaml
goals:
  - id: documentation
    name: Documentation
    objective: Keep docs current
    sources:
      - type: markdown
        reference: /workspace/docs
        credential_ref: DOCS_ACCESS_TOKEN
    routines:
      - name: intake
        template: intake
        executor_type: agent
        executor_id: source-reader
        cron: "0 9 * * 1-5"
```

Set `enabled=False` on a Python `Routine` (or `enabled: false` in YAML) to
create it visibly but inactive. The default is `True`. Enable it later from the
UI or `POST /company/routines/{id}/resume`. The initial value applies only when
creating a routine; startup preserves saved enabled/disabled choices and other
human edits. The same flag is accepted when creating a routine through the API
or the sync/async `CompanyManager` and Company tools.

The executor must already be registered; an invalid declared target fails startup
with an error naming the Goal, the Routine and the executor. Give it `CompanyTools(db)` and
`load_routine_skills()` for reader, Intake and Summary tools. AgentOS binds its
interfaces to custom `CompanyTools(db)` executors automatically; an explicit
`interfaces=` override is preserved, and `summary_tools=False` disables delivery.
Super Agent has no outbound Summary tool; Mini Agent does. Enable the existing AgentOS scheduler and queue to run schedules; the
cookbook only creates and inspects them. Scheduling alone never grants acceptance.
The OS scheduler database owns Routine definitions/history even with a separate
Company database. `metadata.routine_ids` links them to Goals.

The templates are packaged `SKILL.md` files under `agno/company/skills`, loaded
through `LocalSkills`. Creation snapshots the selected Skill's instructions into
the schedule, with the Goal id explicitly included in the model message.
Following scheduler behavior, restarting or editing a Skill or code declaration
never overwrites saved schedule instructions.

### Update saved Routine instructions

For an existing Routine, inspect its saved instructions before upgrading a
proposal workflow. Keep its custom objective, evidence requirements and constraints,
and add the Project approval step: create Backlog proposals in a suitable Project,
then wait for human approval before accepting or running its Tasks.

Apply the **complete revised instruction text** with an authorized PATCH:

```http
PATCH /company/routines/{routine_id}
Content-Type: application/json

{"instructions": "Your complete revised instructions, including the Project approval step."}
```

The `instructions` field replaces the saved text; it does not append a paragraph.
Supply the instruction text only, without the stored Goal-context prefix;
the endpoint adds that context. Do not send the schedule's raw payload or
delete/recreate the Routine. An instructions-only update retains its ID, owner,
executor, cadence, run history and acceptance policy. Keep customized instructions
instead of replacing them wholesale with a new template.

Make the update between runs. A scheduled Routine can be paused while editing
and resumed afterward; on-demand Routines cannot be paused. An in-flight run may
still use its original instructions. Read back the saved instructions, restart,
and verify a subsequent run can create Backlog proposals before Project approval.
Acceptance and execution still wait for approval. Existing Task auto-accept policies
still apply where configured; this edit does not grant Project approval or change them.

### Source readers

Source types are `git` (a local checkout), `markdown` (a
file or directory), `website` (a single page) and `slack` (the threads started lately in
one channel, described below). Optional `config.paths` limits
local reads to relative files. Workspace exclusions and path confinement apply;
credential references name environment variables, whose presence diagnostics
report without disclosing values. These readers use local files or an unauthenticated
website GET: `credential_ref` is a diagnostic prerequisite, not an authentication
adapter, and its value is never passed to an executor or reader.
Source reads require `sources:read`, not a separate filesystem grant.
`read_goal_source` without `path` returns a content-free index (`data`,
`total_count`, `next_offset`). Use a filename glob in `pattern` and `offset`/`limit`
to page through it. Discovery does not open document contents. Pass a returned
`path` to read one document; the response contains evidence and up to 8,000
characters by default (`max_chars` can be 1..16,000). `next_content_offset` lets
you continue a large document using `content_offset`. Every tool response is
capped at 64 KiB of serialized JSON, including metadata. The full-document
`content_hash` must stay the same across fragments; reread if it changes.
Selection can narrow but never expand a human's `config.paths`, and Workspace
exclusions and root confinement still apply. Website Sources only read their
configured URL. The programmatic whole-Source `read_source` API still skips
undecodable/oversized directory entries and reports `skipped_paths`; explicit
selected-file reads fail on reader errors.
Source reads produce evidence with the run id,
a SHA-256 hash of reader content, and a link. Task deduplication is per Goal,
including completed and soft-deleted proposals. Failed reads create no proposals.
Reader failures fail the executor and Routine run, appear in Routine history,
and contribute to the Goal's failed attention count. Routine authority uses
the configured Source's confined reader under `sources:read`; the human creating
the Routine does not need an additional `filesystem:read` grant.
Reading files creates no Tasks. The reader first decides whether useful work is
needed, then supplies a title, concise brief, selected `evidence_links`, an
`evidence_hashes` mapping from each selected link to the `content_hash` observed
in the preceding read, and a stable Source-local `proposal_key` to Intake.
Intake rereads only the selected links, verifies their hashes, and rejects
evidence changed since observation. Read again and reconsider the proposal after
such a rejection. It stores hashes and links, without copying document content
into the Task. Reuse the issue key across content and wording edits; a distinct issue
has a distinct key. Database uniqueness remains scoped to the Goal.
Routines must use evidence-backed Intake: plain `propose_company_task` and
Company service Task creation reject Routine authority. Human and Super Agent
proposals retain their normal behavior.

#### A Slack channel

`Source(type="slack", reference="#bugs", config={"lookback_hours": 24})` reads the
threads started in one channel, given by name, in the last `lookback_hours`: 24 by
default, 168 at most. Each thread is one document: the first message and the replies it
has when it is read, with who wrote each and when. Its link is the permalink of the first
message, which opens the thread in Slack, and its `path` in the index is the thread's
timestamp. `22_slack_channel_source.py` runs it.

- Name the channel on the Goal's Source. A channel the Slack bot is a member of can be a Source. What people
  write there reaches Task titles and briefs on the Company board, and from there what
  Super Agent reports.
- The reference is the channel's name, `#bugs`, or its channel ID.
- The channel Super Agent posts its own reports to is never read, by name or by ID, also
  after it is renamed.
- A Source added in chat or through the API is stored under the channel's name and bound to
  the workspace and channel ID it stands for that day. A rename does not move it to
  another channel. A Source declared in code is bound the same way, by the first read
  that finds its channel, and it keeps that channel across restarts. A channel a person
  added in chat and the same channel declared in code are one Source.
- The channel is read with the token of the Slack interface on AgentOS. A Slack Source
  takes no `credential_ref`.
- The bot must be a member of the channel: invite it. Adding a channel it is not in is
  refused with the next step, "Invite me to #bugs, then ask me again.", and nothing is
  saved. A declared Source for such a channel fails each read until the bot is invited.
- One thread is one Task: a later scan that proposes work from the same thread gets the
  Task that exists, whatever key the model gives. The Routine is told to cite one thread
  per proposal.
- A read that finds no thread says the channel was read and nobody posted. A read Slack
  refuses, as for a missing permission, is an error and fails the Routine run.
- The bot's own messages are left out, and a thread the bot started is not a document, so
  a Routine never proposes work from what the bot itself posted.
- The window selects by when a thread started, not by its latest reply. A thread started
  inside the window is read again on each scan, so a reply that comes later is seen. A new
  reply to a thread that started before the window is not seen, however often the Routine
  runs: keep the window longer than the time people take to answer. `lookback_hours` is not
  how often a Routine runs. At most 200 threads are listed, and 200 replies read per thread.
- The index gives, for each thread, the start of its first message and its reply count, so
  the Routine reads only the threads that may hold work. Each thread it reads is one tool
  call, and a run stops at the tool call limit (96 by default). A post that shows no text
  and has no replies, as an image alone, is not listed.
- The read uses only the bot token. The signing secret is what the Slack interface needs
  to accept events from Slack.
- With several Slack bots attached to AgentOS, a Source says which workspace it reads:
  `config={"team_id": ...}`. Without it the read is refused; no bot is picked for it. Two
  bots in the same workspace are also refused: a Slack Source needs exactly one.
- The Slack app needs `channels:history` and `channels:read` for a public channel, and
  `groups:history` and `groups:read` for a private one. The manifest in
  `agno/os/interfaces/slack/manifest.json` lists all four. An app installed without one
  of them must add it and be reinstalled to the workspace; the read says which is missing.
- The same setup works from chat with Super Agent. "Monitor this channel", said in a Slack
  channel, uses that conversation's channel ID and workspace. "Monitor #bugs", said anywhere
  else, finds the channel by name through the Slack interface. Either way Super Agent
  creates the Goal, its Source and a Routine, and asks how often to check when that was
  not said. A Routine or Task run cannot add a channel. Asking for a channel the Goal
  already declares in code returns that Source.
- A Routine created in chat on a Goal that reads a Slack channel only proposes: its
  auto-accept is stored off.
- Anyone in the channel can write a message, so every proposal of a Goal that reads a Slack
  channel waits for a person, also where the Routine's auto-accept is on. A policy accepts
  them only when its `source_ids` names every Slack channel and GitHub Source of the Goal.
- An alert an integration posts is read as it shows: the text of its blocks and attachments,
  its fields, and each button with the link it opens. The evidence link stays the thread's
  permalink in Slack.
- A channel is its workspace and channel ID, so one channel is one Source on a Goal however
  it is named, and one thread is one Task whichever Source read it.

`/company/routines` wraps the scheduler. Writes require both `routines:write`
and `schedules:write`; histories require `routines:read` and `schedules:read`.
Routine creation saves the schedule disabled, links its id to the Goal, then
activates it through the scheduler. If linking or activation fails, retrying the
same request as the same creator resumes the pending creation. Edited requests
and already-created schedules still return 409; a retry never undoes a deliberate
pause. Resume also repairs a missing Goal link before activation.

Routine reads and histories are company-wide, including under user isolation.
Like Projects and Tasks, any caller with the Routine write scopes can add a
Routine to any active Goal, including an unowned declared Goal, and edit,
pause or resume any Routine; the creator stays recorded on the schedule.
Pause/resume use scheduler disable/enable and its filtered state response; saved
authorization claims are never returned. Routine schedule names follow scheduler
validation, including the 255-character limit on `goal_id + "." + name`.
Invalid names return 422 before creation, including setup. Sources use `sources:read`,
`sources:write` and `sources:delete` on any Goal.
`POST /company/setup` uses `goals:write` to seed a blank deployment; nested
Sources and Routines also require their own write permissions. Retries and
restarts repair interrupted creation and linking, retain existing edits and do not
restore archived records. Setup returns 201 for creation and 200 for a retry.
If the deployment already has Goals other than this setup identity, setup
returns 409.

Summary uses Goal metadata such as
`{"summary": {"interface": "slack", "destination": "C012345"}}` and the matching
interface configured on AgentOS. The executor supplies its narrative to
`summarize_company_goal`; the page includes counts, that narrative, changes
since the last delivered summary, and failed-Task details. Summary updates the versioned
`summary.md` Goal wiki page before delivery. Delivery receipts and the last
delivered snapshot persist in a separate Goal filesystem namespace, outside
the wiki and executor input, so report retention cannot resend a delivered run or
reset the change baseline. Existing report receipts migrate before expiry.
A repeated run does not resend after intervening successful runs;
a transport failure remains a failed run with the report retained and the previous
delivery baseline unchanged. The baseline advances with the receipt only after
transport succeeds, so the next report still includes undelivered changes. Provider
retry guarantees still apply if a process dies after sending but before recording
success. No live messages are sent by this cookbook.

Task evidence identity and deduplication are part of the initial Company schema.
Task responses expose `origin`, `routine_id` and `dedupe_key`. Human-created Tasks
have origin `human`, agent proposals, including Super Agent's, have `product_manager`, and Routine
proposals have `routine` with the trusted Routine id.
Automatic acceptance is opt-in as described below.


## Automation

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

`09_task_session_ownership.py` demonstrates Alice starting attempt 1 and Bob
starting attempt 2, with both runs owned by Alice and distinct `started_by` entries.
Run it with SQLite or `COMPANY_DB=postgres`; it uses a local workflow and the durable
PostgreSQL queue without a model call.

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

Run both behaviors without a model call:

```bash
COMPANY_AUTOMATION=1 .venv/bin/python cookbook/05_agent_os/30_company/06_execute_tasks.py
COMPANY_AUTOMATION=1 COMPANY_DB=postgres .venv/bin/python cookbook/05_agent_os/30_company/06_execute_tasks.py
```

The example advances the existing schedule's due time to avoid an hour-long
wait. The poller still claims the schedule, and Tasks still enter the ordinary
executor run route and durable queue. A pending submission retains its original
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
own code or YAML may carry `auto_accept`; see "auto_accept: one switch" below.
`POST /company/setup` and the chat tools that create Goals cannot.
Executors and Mini Agent hold no `schedules:write` or SchedulerTools.
Private authorization is removed from public payloads and executor input;
Routine metadata is data, never a source of broader executor authority.

### Refresh, completion and retention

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

Archived records are kept until a person deletes them. To clean them up
automatically, set `GoalsConfig(delete_archived_after_days=30)`. Company's
hourly automation then deletes Goals, Projects, Tasks, Sources and Routines for
good once they have been archived longer than that. It is unset by default, and
a Task in progress is never deleted.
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

### auto_accept: one switch

```python
Routine(name="maintenance", instructions=MAINTENANCE, auto_accept=True)

# With a named worker
Routine(..., auto_accept=AutoAccept(default_executor="codex-engineer"))

# With a named worker, and a list of the executors a proposal may suggest
Routine(..., auto_accept=AutoAccept(default_executor="codex-engineer", executors=["writer"]))
```

**Findings-only Routines default to off.** They cannot propose Tasks, so they
need no personal grant. Any member with permission to run the Routine can
trigger it. Existing Routines keep their saved setting.

**Routines that propose work default to on.** A Routine gets `AutoAccept()` when a
person omits `auto_accept` in `POST /company/routines`,
`POST /company/setup`, or Super Agent's `create_goal_routine` and `create_company_goal`.
The policy is authorized as that person and stored with their grant, exactly as when
they turn it on afterwards, so the Routine's accepted work runs under their permissions
and only they or an admin can trigger it manually. Where the deployment has neither
authorization nor user isolation, requests carry no identity and anyone may trigger it. Send `"auto_accept": false`, or ask
Super Agent to create it with auto-accept off (`leave_auto_accept_off`), to leave it
off. The create response carries `auto_accept_note`, and the chat tools' results carry
`auto_accept` (`routines_auto_accept` for a Goal's Routines), saying whether it is on,
its limits and how to change it. The synchronous chat tools create the Routine with
auto-accept off and say so: the policy is authorized through the Routine API, which
needs an asynchronous run. A caller who may not authorize the
policy (a service account, or a person without `tasks:write`, `projects:write`,
`wiki:read` or run permission on Mini Agent) still creates the Routine, with
auto-accept off and the reason in the note. A Routine declared in code or YAML is not
changed by this: it keeps what its declaration says, and stored Routines keep their
setting.

`auto_accept=True` means: a Project this Routine proposed is approved, its Tasks
are accepted and run, and finished work waits In review for a person. Nothing
completes a Task but a person. Every step runs in the automation tick; no run
approves or accepts anything.

`auto_accept` takes `True`, `False` or an `AutoAccept`. `True` is `AutoAccept()`.
Every field has a default:

| Field | Default | Meaning |
| --- | --- | --- |
| `default_executor` | `miniagent` | ID of the agent, team or workflow that runs a Task whose proposal suggests no executor. |
| `executors` | none | IDs of the executors a proposal may suggest. Left out, any registered executor is accepted. Set, a proposal that names another waits for a person. Mini Agent and `default_executor` are always allowed and need not be listed. |
| `approve_projects` | `true` | Approve a Project this Routine proposed, when one of its Tasks is accepted. With `false`, a person approves each Project and the policy accepts and runs its Tasks. |
| `max_open` | `5` | At most this many of the Routine's Tasks are Ready, In progress or In review at once. Applies when `limits` is not set. |
| `limits` | none | Optional lifetime count and expiry, as before. A policy without it has no expiry: you turn it off. |
| `source_ids`, `work_scope`, `required_checks`, `complete_projects` | as before | Unchanged. |

- **The bound.** The review queue is the brake. When five of the Routine's Tasks
  are open, the next proposal waits in Backlog until a person completes or
  cancels one. A Task whose run failed waits In review, so it still counts
  until a person completes it, returns it to Backlog or cancels it. Retrying it does not free
  its place: the Task is In progress again.
  `get_company_goal` and a Backlog or unfiltered listing from `list_company_tasks` return
  `auto_accept_at_limit` for a Routine that is waiting this way.
- **Projects.** A Routine's Project takes its ID from the Goal, the Routine
  and the name. Only such a Project is approved, and only at the moment one of
  its Tasks is accepted. A Project a person or another Routine proposed, or one
  renamed since, waits for a person.
- **Executors.** A Task runs on the executor its proposal suggests, or on
  `default_executor` when it suggests none. The Task's acceptance records which:
  `executor_chosen_by` is `proposal` or `default`. With no `executors` list, any
  registered component a proposal names can be chosen, so a Source that a
  Routine reads can influence where its Tasks run; set `executors` to limit
  that. Every executor a policy names must be registered and pass the executor
  checks, and the person who sets the policy must be allowed to run each one.
  Super Agent and Platform Builder are refused.
- **IDs only.** A policy names executors by ID, and the kind (agent, team or
  workflow) is read from the registry. Studio components cannot share an ID
  across kinds. Components defined in code can; a policy that names such an ID
  is refused, never guessed. Give each component its own ID.
- **A Task on Mini Agent** that a policy accepted holds no run tools, and on an
  executor with its own run tools those tools refuse. Work that needs a real
  worker names it as the executor, in the policy or on the proposal.
- **A policy saved with `executor_type` and `executor_id`** keeps working. It
  allows that one executor and uses it by default, approves no Project, and keeps
  its version and its acceptance count. The API still reads those two fields, and
  a policy sent in that shape means the same: `default_executor`, a list of that
  one ID, and `approve_projects` false unless the request says otherwise. A
  stored policy read from the API and sent back unchanged is not rewritten.
- **Where it is set.** In a Routine declaration in code or YAML, through
  `POST` or `PATCH /company/routines` (`"auto_accept": true` or an object), from
  the UI, or from chat. A declaration applies when the Routine is first
  created. After that the stored Routine is the record: removing `auto_accept`
  from the code does not turn it off on a Routine that already exists, and
  adding it does not turn it on.

**What a declared policy runs as.** A policy a person sets through the API, the
UI or chat runs under that person's saved permissions, as before. A policy
declared in code has no person behind it, so the two kinds of deployment differ:

| | Authorization off | Authorization on |
| --- | --- | --- |
| What you write | `Routine(..., auto_accept=True)` | The same |
| At startup | The Routine runs on its schedule and its policy acts | The Routine and its policy wait. Code cannot give a Routine a person's grant, so its runs are refused and the tick accepts nothing |
| What a person does | Nothing | One action, once: turn auto-accept on for the Routine. In chat that is "turn on auto-accept for the feedback-intake Routine" and one confirmation. Through the API it is `PATCH /company/routines/{id}` with `auto_accept` |
| After that | | The Routine runs on its schedule and its declared policy acts, both under that person's saved permissions |
| While it waits | | `get_company_goal` and a Backlog or unfiltered listing from `list_company_tasks` return `auto_accept_waiting_for_a_person` with the Routine, so Super Agent says it is waiting when asked for the Goal's status or for what needs a decision |
| Who each decision is recorded as | The Routine and the policy version, with `declared` | The Routine, the policy version and that person |

- **Turning it on from chat keeps the Routine's policy.** A Routine that has a
  policy keeps it: one its code declares, or one a person set. Naming an
  executor in the request changes its `default_executor` only, and a policy that
  did not change keeps its version. The defaults are for a Routine with no
  policy. Through the API, `"auto_accept": true` writes the default policy, so
  send the fields to keep them.
- **With authorization off**, every caller is a trusted operator. The tick
  checks that the Routine is enabled and its policy unchanged, that the proposal
  is this Routine's own and in its Goal, that the executor is registered and
  passes the executor checks, the bound, and the policy's server checks. The
  Task run has no person's permissions to check against. It still cannot change
  schedules, approve, accept, review or complete work, turn auto-accept on,
  create Goals or Routines, or edit company details. A Task run on any
  executor is bound to its Task's Goal for Company writes. On Mini Agent it
  holds the Company read tools and can update the status page of its own
  Goal. With a named executor, that executor's other tools are its own.
- **The declared marker** is written only when the deployment's own declaration
  first creates the Routine, in the same write as the Routine. A Routine that
  already exists under the name keeps its grant. The Routine API and the chat
  tools write the person's grant instead, so a person who changes a declared
  Routine's instructions, executor or policy makes it theirs. The generic schedule routes
  refuse a Company Routine and drop the key from any other schedule, the
  ScheduleManager drops it from every write, and Platform Builder's schedule
  tools take no payload.

**From chat.** `turn_on_routine_auto_accept` pauses and shows the Routine's name,
its Goal's name and the default executor when the person named one; it
refuses when a name is not the stored one. For a Routine that already has a
policy a person set, the confirmation also shows that policy on one line in
`kept_policy`. A call without it changes nothing and replies with the line, so
Super Agent asks again with the policy shown. `turn_off_routine_auto_accept` does
not pause. Both go through the Routine API's PATCH handler as the chatting
person, so they need what PATCH needs: `routines:write`, `schedules:write`,
`tasks:write`, `wiki:read`, `projects:write` and run permission on the Routine's
executor and on each executor the policy names.

**The Routine API response.** A policy is returned with every field and the
value in force, including for a policy stored in the earlier shape. For one
release it also carries `executor_type` and `executor_id`,
set from `default_executor` and marked deprecated in the schema, so a client
that reads them keeps working.

**On the record.** Each automatic approval and acceptance carries `auto_accept`
with the Routine ID and the policy version, `declared` for a declared policy,
and on an acceptance whether the executor came from the proposal or the default.
`get_company_goal` returns the latest 20 as `automatic_decisions`, read from
the Goal's 100 most recently changed Projects and Tasks. It reads them only
for a Goal that has a Routine with a policy.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/30_company/15_policy_source_to_done.py
```

### Bounded Project completion

`auto_accept.complete_projects` defaults to `false`, preserving existing Task-only
policy fingerprints and budgets. Set it to `true` on a
Refresh Routine to allow the automation tick to accept its persisted completion
proposals. The human author must also hold `projects:write`. Refresh itself only
proposes completion and archives eligible terminal work; it never accepts Tasks
or transitions a Project to Done.

Completion uses the same executor/run permission, Source and Goal/Project
scope, required checks, expiry and count as Task acceptance. The proposed
Project must still be active, its Tasks (including archived Tasks) must all be
terminal, and its stored Refresh proposal must still match those facts. Checks
receive the Project as the work record, with `project_id` set to its ID and
`evidence` collected from its Tasks. The policy supplies the executor fields and
its executor still requires registry validation and the human's run permission.
`has_source_evidence` re-reads that evidence;
a Project without evidence fails Source bounds and that check. `project_active`
and `executor_registered` work without application registration.

Each distinct Project completion spends one slot in the same per-policy budget
as distinct Task acceptances. Archived records still count. The completion
permission is part of the policy fingerprint; changing it creates a new policy
version. Project completion creates no executor run. Existing Task completion
still requires human review.

### Custom Routines and discovered websites

Website Sources use public HTTP(S) addresses on standard ports. Each read checks
all DNS answers and pins the connection to an allowed public address; redirects
must stay on the configured origin. Private, loopback, link-local and reserved
local hosts are refused. Downloads use a 4 MiB byte limit and a 30-second deadline
covering resolution, redirects and streaming. Compressed responses are refused
to keep the byte bound meaningful. These restrictions apply to human-added and
agent-added website Sources; local files remain human-configured Sources.

Team executors record the team's injected id in `config.metadata.agent_id`.
Routine authority is bound to its Goal even with isolation disabled. Ordinary
schedule mutation routes refuse Company-managed rows; use `/company/routines`.
The scheduler also checks the Goal before dispatching a Routine left enabled on an archived Goal by an older deployment.

Repeated Routine Project proposals reuse an identity derived from Goal,
Routine and proposal name, preserving human edits and archives. Intake's Task
dedupe survives completion and archive; a returned row with `deleted_at` set is
an archived existing proposal, not newly created work.

When YAML declares the Goals, you can still pass `goals=GoalsConfig(model=model)`
to select a model in Python. AgentOS raises an error if you supply declarations
in both places.

Summary serializes delivery per Goal with a versioned lease. A live overlapping
delivery is refused; retry after it finishes. A lost worker's lease expires after
ten minutes. Transport is bounded to one minute. Delivery remains at least once
across a crash after sending but before recording its receipt; interfaces do not
provide a common transactional delivery guarantee.

Run `08_custom_routines.py` to create a Routine with `skills=["scan-sources", "propose-task"]`
and release-specific instructions. Index its local release notes, then add an attributed
website through `CompanyTools`.
The example is offline; the integration tests execute custom and search-style
Routines through the scheduler and durable queue on all four SQL adapters.

A Routine can supply instructions, skills, a template, or a combination. Agno copies
the selected skills into the scheduled message in list order, followed by the
Routine's instructions. `scan-sources` enables the same per-Source coverage report
as `template="intake"`. A successful skill-based scan keeps the executor's answer
in `output.content`, with coverage and proposals in `output.sources` and `output.tasks`.
Use `propose-task` alone for work based on known documents.
The existing `template=` supplies default instructions when explicit instructions
are omitted. Name, instructions, executor type/id, cron expression and timezone can
be edited with PATCH. Executor edits reuse scheduler authorization and target
checks. If a policy is present, executor edits also recheck the human's permission
to run the policy executor and re-stamp the grant. Editing instructions preserves
the policy fingerprint and its spent acceptance budget. Each run uses the saved
message. Editing instructions on a Routine with `skills` reapplies those skills
to the new text. On skills Routines, `payload.metadata.instructions` holds the
authored text and is empty when the skills supply all instructions.
A Routine with `template: null` never completes Projects automatically, even
when its policy sets `complete_projects: true`.
A custom Routine does maintenance only when it calls the Refresh tool, and
Summary bookkeeping only when it calls the Summary tool.

Super Agent and executors can call `add_goal_source(goal_id, reference, config=None)`
when granted `sources:write` and permitted to write the Goal. Repository and
path Sources remain human-added. Source storage has a single existing JSON
field, `config`: server-stamped `config.metadata.agent_id` or
`config.metadata.team_id`, plus `config.metadata.run_id`, identify the first discovery.
The tool adds website Sources only; there is no `type` argument. These fields are not
reader options or model-supplied identities. Matching additions reuse the same
Source; conflicting settings or archived references are refused with the existing
Source id. Policies may name these website Sources in `source_ids`;
`has_source_evidence` reads and verifies them like human-added Sources.
A human can inspect provenance in GET `/company/sources`, archive
through POST `/company/sources/{id}/archive` and delete through DELETE `/company/sources/{id}`. AgentOS applies its isolation setting to
custom Company toolkits. Non-admin scoped tokens missing a subject are rejected
under isolation on Company reads as well as writes; the existing administrator
exemption is unchanged.

Summary's unresolved failures match attention: only Tasks `in_review`, or still `in_progress`,
with an ERROR or CANCELLED execution result appear under Failed Tasks. Moving
work on or archiving it removes that unresolved failure without deleting its
execution history.

## Routine controls and on-demand work

`GET /company/routines/{id}` returns the same Routine shape as the list.
Create, read, update, pause, and resume responses include `schedule_type`
(`scheduled` or `on_demand`) and `last_run`. The latter is null before the first
run, then contains `status`, `triggered_at`, `completed_at`, `run_id`,
`session_id`, `error` and the execution principal (`user_id`). List pages fetch the latest runs together in one
query. Run history remains at `GET /company/routines/{id}/runs`.

Omit `cron` (or use null) to create an on-demand Routine in code, YAML,
setup, or `POST /company/routines`. It stays enabled with `next_run_at: null`
and is never claimed by the poller. `PATCH /company/routines/{id}` with a cron
makes it scheduled; `{"cron": null}` removes the schedule and keeps history.
On-demand Routines cannot be paused, and resume returns 409 while one is enabled;
a disabled on-demand Routine resumes.

`POST /company/routines/{id}/archive` archives a Routine: it is paused, records
`deleted_at`, keeps its run history, leaves the Goal's Routine list, and is hidden
from reads, lists and attention counts unless `include_deleted=true`.
`POST /company/routines/{id}/restore` relinks it under an active Goal; a
scheduled Routine comes back paused, an on-demand one comes back enabled.
`DELETE /company/routines/{id}`
removes the Routine, active or archived, with its run history and its Goal
link. Archive and delete return 409 while a run is executing; cancel it first.
Archive and restore need `routines:delete` and `schedules:delete`; delete needs
`agent_os:admin`, set in the scope mapping. A Routine declared in code is created again on the next
startup unless its declaration is removed.

On-demand execution is a scheduler rule for all schedules. The generic schedule
API accepts an empty or omitted cron on creation and an empty cron on update;
omitting it from a PATCH preserves the current cron. Schedule responses expose
an empty stored cron as null. These schedules run only through trigger, with
`next_run_at` remaining null across polling, restart, and pause/resume.

With the scheduler enabled, `POST /company/routines/{id}/trigger` starts one
execution and returns its schedule-run record when it finishes. It uses the
same owner and executor permission checks as the other Routine controls;
paused Routines return 409. Automation and non-Company schedule IDs return 404.
A concurrent GET exposes the live `last_run.run_id` and `session_id` while
execution is running. `POST /company/routines/{id}/cancel` stops that run through
the executor's cancel route, with the same Routine scopes as pause and resume plus
the caller's run permission on the executor. It returns 409 when no run is running.
The schedule run then records `cancelled` with the error `Run was cancelled`; a
cancelled run is not retried and does not count as a failed Routine.

`08_custom_routines.py` demonstrates on-demand declaration, single read, pause,
resume, and adding/removing a cron without calling a model.


## Named arguments for Company mutations

The long `CompanyManager` and `AsyncCompanyManager` mutation methods require
keyword arguments: `create`, `create_project`, `create_task`, `transition_project`,
`transition_task`, `write_wiki`, `log_decision`, `create_source`, `add_source`,
`intake`, and `summarize`. Name the fields explicitly, for example
`manager.create_project(goal_id=goal["id"], name="Release")`. The sync and
async signatures match; short lookup and update methods retain their existing
calling convention.


Routine `last_run` uses creation-ordered scheduler history identifiers to resolve
executions started within the same second. History IDs are opaque strings; they
are distinct from the executor `run_id` used to cancel a live run. Existing history
is retained, although the order of old UUID-only records with identical timestamps
cannot be reconstructed. Pause and resume return the same Routine resource shape
as a single read, including `last_run`.

Python `ScheduleManager.update(enabled=True)` and `aupdate(enabled=True)` re-arm
recurring schedules using their current cron and timezone. On-demand schedules
remain enabled with a null deadline. Clearing a cron during execution also keeps
the deadline null after release on SQL and MongoDB storage.

### Sandboxed engineering executors

[09_sandboxed_engineers.py](09_sandboxed_engineers.py) configures one reusable
ClaudeAgent and one CodexAgent with `repositories=[Repository(...)]`. Select either
with `--executor claude` or `--executor codex`. Both use the public
`octocat/Hello-World` repository, Docker `network="isolated"`, and an explicit
`checkpoints=FileCheckpointStore(...)`. `--config-only` makes no model calls.

The Goal has a matching git Source URL and `config.branch` names its default
branch. The agent's Repository config selects the checkout branch. Acceptance
checks the URL; the sandbox resolves and publishes the commit on its first turn.
The first successful completion records the pin, including a successful retry
after an earlier failed or cancelled attempt. The Task retains
`{source_id, url, branch, commit}` in `metadata.checkout` and later attempts
reuse its session and verify that pin at completion. Recovery of a completed run
uses the same pin validation and saves the checkout atomically with its result.
A checkout validation error can be retried after repairing its cause. Reacceptance
requires a sandboxed executor with the same repository and branch once a checkout
is pinned. Use a new Task for a non-sandboxed executor or a different repository.
Sandboxed Tasks run side by side: each Task has its own session, so its own
sandbox, checkout and checkpoints. `QueueConfig.max_concurrency` bounds how many
background runs of any kind execute at once on each replica: it is not a limit on
sandboxes alone, and two replicas at 4 can run eight. Ordinary agents remain eligible
and report `sandboxed: false`. This marker is derived from the component and
cannot be set on a Task.

Deployment requirements:

- PostgreSQL for executor runs and the durable queue; Redis for queue coordination.
  SQLite is supported for local Company records, but sandbox executor state is
  PostgreSQL-backed.
- An explicit checkpoint store on one host, or a shared checkpoint filesystem
  across replicas. Local checkpoint directories are not portable between hosts.
- Docker with `network="isolated"` (or AgentCore with network access). Egress
  filtering belongs to the deployment. No Docker socket or privileged container.
- Set `workspace_mb` for the shallow clone and tools: this example uses 2048 MiB,
  suitable for an Agno checkout plus a virtual environment. Checkpoints have a
  1 GiB cap. Set `execution_timeout` for the intended test run; the example uses
  1800 seconds within the provider lifetime.
- For Agno development, build the engineering image with development dependencies,
  PostgreSQL/pgvector and Redis running as unprivileged processes with disposable
  data under `/tmp`. Run targeted tests there; full CI remains the release check.
- Public repositories need no git credentials. Private repositories use a
  read-only token in `Sandbox.env["GITHUB_READ_TOKEN"]`; the matching Source's
  `credential_ref` must be `GITHUB_READ_TOKEN`, and acceptance checks that the
  executor has that variable in `Sandbox.env`. Never pass a write credential to
  the sandbox. Local-path git Sources remain read-only; URL Source HTTP reads
  and publishing are outside this example.

Set `SANDBOX_IMAGE`, `SANDBOX_CHECKPOINTS`, `DATABASE_URL`, and `REDIS_URL` for your
deployment, plus the selected harness's model API key. Running the example
without `--config-only` makes a real model call and leaves its Task for review.

### Attention page

Use `GET /company/attention/items?view=all&page=1&limit=20` to show every pending decision
the caller can read. Use `view=me` for **For you** and `view=shared` for **Shared**.
A proposal waits in Shared. When someone starts or retries a Task, questions, failures
and reviews from that attempt appear in For you for that person. Automatic Routine outcomes stay shared.

Each row includes `created_by` with a `type` and nullable `id`, and `waiting_on_user_id`
(null for shared decisions). For example, if Intake proposes a Task and Alice retries it,
the creator stays `{"type": "routine", "id": "intake"}` and the retry waits on Alice.
Filter the full list with `?view=all&creator_type=routine&creator_id=intake`.
Creator types are `user`, `routine`, `schedule`, `service_account` and `unknown`.
New scheduled work carries its schedule ID, including when authorization is off. When an older
record contains only a principal, Attention returns that principal. If neither is recorded it returns `unknown`.

Use the same view, creator filters and optional `goal_id` on `GET /company/attention/counts`.
Omit `kind` for badges covering every category. Apply the selected `kind` to the items request
and use its `meta.total_count` for pagination.

Omitting `view` keeps the original `team` behavior. For signed-in users this matches Shared.
On deployments without personal identities, legacy Team shows all readable decisions.
Rows are ordered by oldest wait, record type, then ID.

Use the row's `record_type` and `record_id` to open `/company/tasks/{id}` or `/company/projects/{id}`.
Render the returned actions. For an `answer` action on attempt 2, send:

```http
POST /company/tasks/{id}/transitions
Content-Type: application/json

{"target":"ready","reason":"Use the main branch.","attempt":2}
```

The response contains the saved Task in Ready. Its last transition holds the answer and the
question it answered. Starting the next attempt is separate. On 409, refresh the list and Task.
Other decisions open the record for review.

A Goal's Tasks come from `GET /company/tasks?goal_id=release`, including Tasks in the Default
Project. Load its board with `GET /company/tasks?project_id=default`.
