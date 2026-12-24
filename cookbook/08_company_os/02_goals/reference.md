# Goal declarations and access

[Company OS](../) · [Examples in this section](./)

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
in the database. See the [manager upgrade notes](../../05_agent_os/29_manager/README.md).

If you switch from explicit to automatic Goals, check `GET /company/routines`.
A Routine that uses a registry-only executor reports `executor_unavailable_reason`
and keeps its saved schedule. To make it runnable, serve the executor on AgentOS
or change the Routine to use a served executor with `PATCH /company/routines/{id}`.

The routes are `GET` and `POST /company/goals`, `GET`, `PATCH` and
`DELETE /company/goals/{id}`, and `POST /company/goals/{id}/restore`.
Lists return `{data, meta}` with `limit` and `page`; reads accept
`include_deleted=true`. Restore requires `goals:delete`, like deletion.
Deleting a Goal archives its Routines with it and keeps their run history. It returns 409 while one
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

## Inspect Source activity and Routine runs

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

See the [Findings reference](../07_findings/reference.md) for reporting, delivery and permissions.

## Sync a declared Goal on deploy

By default, AgentOS seeds a Goal once. Enable sync to update its name, objective,
and the Sources and Routines declared on it when the deployment starts. Sync requires a stable ID.
For an existing Goal, copy its ID from the UI or `GET /company/goals`. For example, add
this Goal to the `goals` list on an AgentOS with Slack and Mini Agent configured.

```python
from agno.goals import Goal, Routine, Source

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

## Editing a Goal's Sources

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

## Running a Routine under sign-in

Declare a workspace account and give it the role your Routine needs.

```python
from agno.goals import Routine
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

## Upgrading from agno 3.2.0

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
