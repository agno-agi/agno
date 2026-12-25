# Scheduler

AgentOS can persist cron schedules, claim due work, call an AgentOS endpoint,
and store each execution attempt. This lesson covers the five ways operators
usually meet that surface: natural execution, REST, direct Python management,
an agentic `SchedulerTools` path, and a scheduled eval suite.

## Scheduler permissions

With managed authorization, `AgentOS(scheduler=True, ...)` provisions the
`scheduler-worker` service account with the `scheduler` role. Inspect its role
in the service-account listing and manage its live scopes in the roles API.
`from agno.os.authz import SCHEDULER` gives you the default scope list.

The default role can dispatch ordinary agents, teams, workflows and Mini Agent,
poll runs and perform Company's scheduled checks. Session browsing is outside
the default role.

To limit scheduled dispatch to one component, configure the account alongside
your other roles. The entrypoint still uses `scheduler=True`.

```python
from agno.os.authz import Authorization, Role, ServiceAccount

scheduler = Role("scheduler", scopes=["agents:miniagent:read", "agents:miniagent:run"])
scheduler_worker = ServiceAccount(name="scheduler-worker", role=scheduler)
authorization = Authorization(roles=[scheduler], scheduler_service_account=scheduler_worker)
```

Submitting and polling a run each check the scheduler's current role. The
person or Routine that owns the work must also have the required permission.
Run history attributes work to that owner. Revoking the scheduler account stops
subsequent dispatch and polling. Work already submitted can finish.

Company's proactive check needs Goal, Task and Project read scopes. Its
automation tick also needs Task and Project writes. Automatic Task dispatch
checks the scheduler's permission for the actual executor and the saved Task
acceptance. The Mini Agent-only example therefore runs the Routine but cannot
run those Company-wide checks.

### Upgrading existing schedulers

Upgrade the API replicas before starting the new pollers. An older API replica
cannot verify the new scheduler credential. If the same replicas serve HTTP
and poll, pause polling during the rollout. Keep the shared
`internal_service_token` consistent across replicas.

Grant the scheduler the component-specific read and run scopes before resuming
existing schedules targeting Super Agent or Platform Builder. Super Agent
uses `teams:superagent:read` and `teams:superagent:run`. Platform Builder
uses `agents:platform-builder:read` and `agents:platform-builder:run`.
The REST API directs new schedules for manager specialists to Super Agent.
The schedule owner also needs permission. A polling denial records the accepted run ID in schedule
history so you can inspect the work already started.

If the default scheduler finds a stored user or role named `scheduler`, or
another stored account named `scheduler-worker`, AgentOS starts and logs a
warning. To resume scheduled dispatch, select a dedicated role and account
with `scheduler_service_account=`.

If the schedule database cannot store service accounts (for example, MongoDB),
the accounts use the configured SQL authorization database. Deployments using a custom
authorization provider keep their existing scheduler transport.

Administrators can schedule custom FastAPI endpoints on `base_app`, in mounted
FastAPI apps, and on the app returned by `get_app()`. For an endpoint without a route scope mapping, the scheduler role needs
`schedules:run`, which the default role includes. Company read and write grants
apply to the in-process checks. The automatic Task dispatch can also submit
the Task it is processing to its run endpoint.

## Files

| File | What it teaches |
|---|---|
| `01_run_in_agentos.py` | Serve an idle scheduler or opt into a recurring greeting with `--minute`. |
| `02_rest_api.py` | Trigger a single on-demand greeting over HTTP and show its history. |
| `03_manage_with_python.py` | Use sync and async `ScheduleManager` APIs, including `page`, `cron`, validation, retry, and timeout settings. |
| `04_scheduler_tools_agent.py` | Let an agent create a schedule while preserving a configured default endpoint and payload. |
| `05_schedule_eval_suite.py` | Schedule a registered eval suite and read the suite's eval run from the schedule run. |

## Prerequisites

Skip PostgreSQL for the SchedulerTools preview. For the other examples, use a dedicated local PostgreSQL database. They default to the
development database on port 5532. To use another test database, set
`SCHEDULER_DEMO_DB_URL` and, for the async Python walkthrough,
`SCHEDULER_DEMO_ASYNC_DB_URL`. The API examples use loopback port 7777.

Start Postgres and export an OpenAI key:

```bash
./cookbook/scripts/run_pgvector.sh
export OPENAI_API_KEY=...
```

`03_manage_with_python.py` does not call a model and only needs Postgres.
The other examples make paid OpenAI calls. Stop each server with Ctrl+C when
you finish. The minute examples repeat until stopped and remove their own schedule on
normal shutdown. Use empty schedule tables for the PostgreSQL servers. After an
interrupted run inspect your development database before restarting.

## Trigger one greeting

Start the scheduler with no recurring work. Keep this server running only for the walkthrough.

```bash
python cookbook/05_agent_os/12_scheduler/01_run_in_agentos.py
```

In another terminal, create an on-demand schedule and trigger a single paid greeting.

```bash
python cookbook/05_agent_os/12_scheduler/02_rest_api.py
```

The client omits `cron`, so the poller leaves this schedule idle. Look for one successful run ID and its attempt number. The client removes its schedule and history after the request. Agent session data may remain in PostgreSQL. Stop the server before switching modes.

## Watch a recurring greeting

The following option starts a paid call every minute until you stop the server.

```bash
python cookbook/05_agent_os/12_scheduler/01_run_in_agentos.py --minute
```

In another terminal, wait for the next completed run.

```bash
python cookbook/05_agent_os/12_scheduler/01_run_in_agentos.py --demo
```

Look for the schedule run ID and the underlying agent run ID. The observer ignores earlier runs and waits up to 200 seconds. Stop the server with Ctrl+C. It removes its own minute schedule on normal shutdown.

## Python management

Use a dedicated PostgreSQL database without a scheduler polling it. These commands create temporary schedules and leave the tables in place. No API key is needed.

```bash
python cookbook/05_agent_os/12_scheduler/03_manage_with_python.py
python cookbook/05_agent_os/12_scheduler/03_manage_with_python.py --async --cron "30 11 * * 1-5"
```

The first command lists two pages and moves a weekday digest from 07:00 to 08:00 New York time. The second uses the asynchronous driver and moves a new digest to 11:30. Both disable the digest before changing its cron expression, then enable it to compute the next run. Each command uses a fresh owner and deletes only its own IDs, even if you try an invalid cron expression.

## SchedulerTools

Preview a 09:00 UTC team brief with one paid agent run. This example uses temporary SQLite and needs no PostgreSQL or running server. Install `agno[scheduler]`, `sqlalchemy`, `openai` and `fastapi[standard]`.

```bash
python cookbook/05_agent_os/12_scheduler/04_scheduler_tools_agent.py
```

Look for `0 9 * * * UTC -> /agents/daily-brief/runs`. The model supplies only the cron expression. The tool fixes the name, endpoint and message. Change the requested time and run it again. The old `--demo` command runs the same preview.

Use `--serve` to explore the two agents at `http://127.0.0.1:7777/docs`. Submit a message to `scheduler-tools-agent` and inspect `GET /schedules`. Each request updates the same preview. The separate `daily-brief` agent has no scheduling tools. Model requests can incur charges.

The preview has no dispatcher. Even an enabled row cannot run automatically in this example. The temporary database goes away on exit. Stop the server with Ctrl+C.

## Scheduled eval suites

Stop the other servers, then start the suite example:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/12_scheduler/05_schedule_eval_suite.py
```

In another terminal:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/12_scheduler/05_schedule_eval_suite.py --demo
```

The schedule calls `POST /eval-suites/{suite_id}/runs`. The executor starts the
suite as a background run and polls its eval run: PASS records a `success`
schedule run, FAIL records `failed` with "N of M cases failed", and a
cancelled suite run records `cancelled`, which is not retried. The schedule
run's `run_id` is the eval run id, so the observer reads the suite summary from
`GET /eval-runs/{run_id}`. On an AgentOS with more than one database, put the
database on the endpoint, for example `/eval-suites/{suite_id}/runs?db_id=...`
(and `&table=...`): the executor keeps them on the run and on the poll.

A schedule can also run the suite in its payload with `POST /eval-suites`; it
runs in the background and is polled the same way. The cases name their agent
or team in the payload, so only an admin can schedule that endpoint, as for any
endpoint that is not a run endpoint.

## Deployment notes

- `scheduler_base_url` is the URL the in-process executor calls. It defaults to
  `http://127.0.0.1:7777`; set it explicitly when AgentOS listens elsewhere.
- When scheduling is enabled, AgentOS creates an internal service token unless
  `internal_service_token` is supplied. The executor sends it as a bearer
  credential. Keep an explicitly supplied value secret; it is for
  scheduler-to-AgentOS traffic, not an end-user API key.
- SQLite supports local development and one local scheduler process. Use
  Postgres when multiple AgentOS workers share schedules: its claim uses an
  atomic update around a `FOR UPDATE SKIP LOCKED` selection so workers do not
  execute the same due row.
- Agent, Team, and Workflow run endpoints must receive a `message` in their
  payload. The executor forces scheduled Agent, Team, and Workflow calls to
  `stream=false` and `background=true`, then polls the persisted run until it
  reaches a terminal state.

## Preview a schedule locally

Install `sqlalchemy` and the `scheduler` extra. [06_preview_schedule.py](06_preview_schedule.py) creates a disabled schedule in an in-memory SQLite database and changes its weekday start from 9 to 8:30 in London.

```bash
.venv/bin/python cookbook/05_agent_os/12_scheduler/06_preview_schedule.py
```

Look for `Enabled False` and `Runs 0`. The script never starts a worker or calls the agent endpoint.
