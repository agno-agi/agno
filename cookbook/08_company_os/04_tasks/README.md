# Manage and run tasks

## Follow an installation guide task

Run from the repository root with Agno and SQLAlchemy installed. This example
uses temporary SQLite and needs no API key. The writer is registered to accept
the assignment. The script records status changes without running the agent.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/manage_tasks.py
```

Follow Alice’s task from `backlog` to `ready`, `in_progress`, `in_review`
and `done`. The last line shows just her completed work. Try changing
`status="done"` to `status="in_review"` in the final query.

Accepting a task freezes its brief and executor. To change the brief, move
the task back to `backlog`, call `update_task` and accept it again.

The batch runner skips files that construct an agent in local mode.
Run the command above to see this example.

## Work without a Goal

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/work_without_a_goal.py
```

The typo goes into the Default Project. The Windows guide has a Project
of its own. Both appear under work without a Goal. The Python version
check inherits its Project's Goal. Try leaving `goal_id` out of the audit
Project and check the two lists again.

## Hand off test results

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/task_handoff.py
```

The reviewer needs the earlier task's handoff note and the actual test
results. Attaching a task includes `handoff.md` and lists the other
filenames. Attach `checks.md` separately to include its contents.

The script prints the saved references and reads the notes locally.
Change the test result and rerun to see the updated text. Both examples
use temporary SQLite and require no model.

## Run a task on a durable queue

Start one loopback server from the repository root. Install Agno with its
`os`, `postgres` and `scheduler` extras. Point `COMPANY_QUEUE_DB_URL` at a
disposable PostgreSQL database. The default URL is
`postgresql+psycopg://ai:ai@localhost:5532/ai`. The server creates tables
in the `company_release_demo` schema. It keeps the history after shutdown.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/execute_tasks.py
```

In another terminal, propose a release note. Copy the response's `id`
into `TASK_ID` in the remaining commands. The workflow formats the brief
and its references without a model.

```bash
curl -sS http://127.0.0.1:7777/company/tasks \
  -H 'Content-Type: application/json' \
  -d '{"title":"Draft the release note","brief":"Setup now checks the Python version.","evidence":[{"reference":"Windows installation review"}]}'
```

Move the proposal to Ready, then start the accepted work.

```bash
curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/transitions \
  -H 'Content-Type: application/json' \
  -d '{"target":"ready","reason":"Reviewed","executor_type":"workflow","executor_id":"draft"}'

curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs \
  -H 'Content-Type: application/json' -d '{"attempt":1}'
```

The start returns HTTP 202. The worker moves the task to `in_review`.
Read the task, its attempts, the review column and pending decisions.

```bash
curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID
curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs
curl -sS 'http://127.0.0.1:7777/company/tasks?status=in_review'
curl -sS http://127.0.0.1:7777/company/attention
```

Look for `COMPLETED` in `last_run.status` and the installation note under
`result.content`. Finishing the workflow leaves the task for human review.

### Start directly from the board

Create another proposal with the first command and use its new ID. Check
`allowed_transitions` for the move to `in_progress`. Start from the backlog
by naming the executor in the run request.

```bash
curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs \
  -H 'Content-Type: application/json' \
  -d '{"executor_type":"workflow","executor_id":"draft"}'
```

Identical starts while the first attempt is running join that attempt.
Once the task reaches review, another direct start returns HTTP 409.

### Let the scheduler pick up ready work

Stop the server with Ctrl+C. Restart with `COMPANY_AUTOMATION=1`, create
another task and move it to Ready. Skip the run request. The scheduler
checks for accepted work every minute. Read the review column again after
the next check. Stop with Ctrl+C when finished.

To try SQLite for local records, set `COMPANY_DB=sqlite` before starting.
This writes to `tmp/company_release_demo.db`. PostgreSQL still holds the
queue. Finish pending work before switching databases.

## Share a task session

Stop the previous server first. This example uses the same PostgreSQL
connection setting as [durable execution](#run-a-task-on-a-durable-queue).
It keeps records in the separate `company_ownership_demo` schema.
`COMPANY_DB=sqlite` puts local records in `tmp/company_ownership_demo.db`
and still uses PostgreSQL for the queue.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/task_session_ownership.py
```

Copy the two tokens from the server terminal into the requests below.
These demonstration tokens expire after 15 minutes or a restart. Keep
them local. The server binds to loopback and makes no model calls.

Alice proposes a task. Use its `id` for `TASK_ID` and start her draft.

```bash
curl -sS http://127.0.0.1:7777/company/tasks \
  -H 'Authorization: Bearer ALICE_TOKEN' -H 'Content-Type: application/json' \
  -d '{"title":"Draft a release note","brief":"The installer now checks Python."}'

curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs \
  -H 'Authorization: Bearer ALICE_TOKEN' -H 'Content-Type: application/json' \
  -d '{"executor_type":"workflow","executor_id":"draft"}'

curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID \
  -H 'Authorization: Bearer ALICE_TOKEN'
```

Repeat the last request until the task reaches `in_review`. Bob can now
start a second attempt. Compare the two `session_id` values.

```bash
curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs \
  -H 'Authorization: Bearer BOB_TOKEN' -H 'Content-Type: application/json' \
  -d '{"attempt":2}'

curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID \
  -H 'Authorization: Bearer ALICE_TOKEN'

curl -sS http://127.0.0.1:7777/company/tasks/TASK_ID/runs \
  -H 'Authorization: Bearer ALICE_TOKEN'
```

When the second attempt finishes, the task transitions identify Alice
and Bob under `started_by`. Both runs share Alice's session and keep
`user_id` set to `alice`. Stop the server with Ctrl+C.

## Inspect a repository in Docker

[The engineering server](sandboxed_engineers.py) registers one Claude and
one Codex agent with a sample public repository. Start by inspecting the
configuration. This creates a local checkpoint directory and prints both
IDs without starting a task, cloning the repository or calling a model.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/sandboxed_engineers.py --config-only
```

### Prepare a local server

Use a dedicated PostgreSQL database for the agents and durable queue
(`COMPANY_QUEUE_DB_URL`) and a dedicated Redis instance (`REDIS_URL`).
The defaults point to PostgreSQL on port 5532 and Redis on port 6379.
Set `SANDBOX_IMAGE` to a Docker image with both coding SDKs. Set
`SANDBOX_CHECKPOINTS` to a directory for resumable sessions. The default
is `tmp/company-checkpoints`. Multiple hosts need a shared store.

Use a disposable Docker environment. Codex runs with `full-access` inside
the container because nested namespaces are unavailable. The container
provides isolation. Keep privileged mode off, keep the Docker socket out
of the container and restrict outbound access to the services needed for
checkout and the selected model. No Git credentials are needed for the
sample. Each task gets a separate session with a 2 GiB workspace, a
30-minute execution timeout and a 1 GiB checkpoint limit.

Set `ANTHROPIC_API_KEY` for Claude or `OPENAI_API_KEY` for Codex. This
example has no authentication. Keep the server on loopback.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_tasks/sandboxed_engineers.py
```

### Choose an engineer

In another terminal, inspect the registered agents and the Goal's git
Source. Create a task and copy its ID into `TASK_ID`.

```bash
base=http://127.0.0.1:7777
curl -s "$base/agents"
curl -s "$base/company/sources?goal_id=inspection"
curl -s -X POST "$base/company/tasks" -H 'Content-Type: application/json' \
  -d '{"goal_id":"inspection","title":"Inspect README","brief":"Read the README and summarize it."}'
```

Choose `codex-engineer` or substitute `claude-engineer` before accepting.
Check the response for status `ready` and `sandboxed: true`.

```bash
task="$base/company/tasks/TASK_ID"
curl -s -X POST "$task/transitions" -H 'Content-Type: application/json' \
  -d '{"target":"ready","reason":"Approved repository inspection","executor_type":"agent","executor_id":"codex-engineer"}'
```

### Run the inspection

The next request starts a Docker task, clones the public sample and can
incur model charges. To stop after configuration and acceptance, skip
this step and stop the server with Ctrl+C.

```bash
curl -s -X POST "$task/runs"
curl -s "$task"
```

Repeat the GET until the task reaches `in_review` or reports an error.
Inspect `result.content` and `metadata.checkout`. After a successful run,
later attempts reuse the session and verify the recorded commit. Use a
new task when changing repository or branch. The repository configuration
on each agent selects the checkout. This example also declares a matching
git Source for the Goal.

Stop the server with Ctrl+C. Database records and checkpoints persist.
