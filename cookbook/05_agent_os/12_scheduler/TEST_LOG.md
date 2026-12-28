# Test Log: 12_scheduler

## 28 December 2026 · Preview before starting recurring work

**PASS** The report and evaluation previews showed disabled rows and zero runs without PostgreSQL or a worker. Both interpreters passed sync and async Python management, invalid cron cleanup, simulated on-demand dispatch and recurrence, tool previews and observer checks. Replaced PostgreSQL with temporary SQLite, intercepted server startup and inspected the one-minute evaluation row twice. Verified cleanup after a simulated shutdown, refusal with an existing schedule, and scripted success, failure, missing schedule and timeout responses. No live dispatcher, provider or PostgreSQL service.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### scheduler_tools_agent.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/12_scheduler/scheduler_tools_agent.py` from the repository root.

**Result:** The integration tests simulated a lost response in default, --demo and --serve modes. The temporary database disappeared in each case.

---

### preview_schedule.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/12_scheduler/preview_schedule.py` from the repository root.

**Result:** The London report moved from 09:00 to 08:30. It stayed disabled with zero runs.

---

### manage_with_python.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/12_scheduler/manage_with_python.py`. Run with a dedicated test database, then repeat with `--async`.

**Result:** Both interpreters used real PostgreSQL 18.1 and psycopg. Both modes moved the digest to 08:00 and to 11:30, showed an empty run history and rejected an invalid cron. Every run cleaned up its schedules while retaining another owner's disabled schedule of the same name. The synchronous example showed two pages. No scheduler or model ran.

---

### scheduler_tools_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/12_scheduler/scheduler_tools_agent.py`. Preview one schedule with the default command or `--demo`. Use `--serve` for the local API.

**Result:** In development and demo the scripted model saved a 09:00 UTC job and updated the same job at noon through the in-process API. The target had no scheduling tools. No dispatcher ran. The default, `--demo` and `--serve` regression tests interrupted the process after the save and found no database left behind. All 152 selected scheduling tests passed in development. Live model behavior remains untested.

---

## Earlier versions

Run again on 2026-12-05 on branch `feat/cron-name`, after the examples moved from
`cron_expr` to `cron`, against live pgvector Postgres with this branch's `agno` on the path.
`manage_with_python.py` passed: `ScheduleManager.update()` and `aupdate()` took `cron`,
and the stored row changed. `run_in_agentos.py` + `rest_api.py` passed: POST and
PATCH `/schedules` took `cron`, and the response carried `cron` (2 runs recorded).
`scheduler_tools_agent.py --demo` passed: the live agent created the schedule and
`GET /schedules` returned its `cron`. `manage_with_python.py` reads `schedule.cron`.

Re-verified LIVE on 2026-11-27 against worktree commit `3e0971a9d` (branch
`feat/eval-suite-routes`) with scheduled eval suites added. All five runnable
files pass against live Postgres: `run_in_agentos.py` fired naturally and
recorded a `success` run;
`rest_api.py` triggered 2 runs, both `success`, across 2 history pages;
`manage_with_python.py` exercised the sync and async managers with 3
validation errors; `scheduler_tools_agent.py --demo` had the agent create
a schedule on `/agents/scheduler-tools-agent/runs`; and
`schedule_eval_suite.py` fired naturally and ran the suite to PASS.

Re-verified LIVE on 2026-08-18 against worktree commit `9ea0b121a`
(branch `feat/studio-3.0`) after the schedules table gained Studio 3.0
provenance columns (`managed_by`, `target_type`/`target_id`, actor stamps,
`disabled_reason`) and `update_schedule` gained its column allow-list. All
four examples pass unchanged against live pgvector Postgres:
`manage_with_python.py` exercised sync + async managers (create, cron
update, paging, 3 validation errors); `run_in_agentos.py` +
`rest_api.py` covered the REST surface including trigger and history
paging (2 runs recorded); `scheduler_tools_agent.py --demo` had the live
agent create a schedule preserving the toolkit's default endpoint and
payload. These generic schedules carry no provenance, which is the
compatibility contract the migration must keep.

Original pass on 2026-07-24 against Agno source commit
`74c0bfb1499c2636aa7c3f1ccd8935ceeb824b4b`.

### run_in_agentos.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the Postgres-backed AgentOS poller and ran the
checked-in observer through a naturally due minute.

**Result:** `GET /health` returned `ok`; `GET /config` returned
`scheduler-agent-os` and `scheduled-greeter`. The five-second poller naturally
claimed schedule `8070cbe2-2c87-43da-9db8-d7ebc441863b` at the next minute.
The executor completed Agent run
`126ea65f-2330-4677-9722-a8ee37692754`, and persisted schedule-run
`sr_01795769581969044000_c9a50f85-53f6-41a0-9e45-d8229059b196` with status
`success`.

---

### rest_api.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran raw REST CRUD, state changes, two manual triggers, and
two pages of persisted history against the live scheduler server.

**Result:** `GET /health` returned `ok`; `GET /config` returned
`scheduler-agent-os` and `scheduled-greeter`. Create, list, detail, PATCH from
`0 0 1 1 *` to `0 9 1 1 *`, disable, enable, trigger, history, and delete all
succeeded. Trigger records
`sr_01795769616713209000_e7cf4dfd-0e32-4fde-b743-0ce6870e48ef` and
`sr_01795769646766519000_5616f789-6599-4eab-9fbc-2f26ce66f09c` appeared on
distinct `page=1` and `page=2` responses with exact top-level keys `data` and
`meta`.

---

### manage_with_python.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran synchronous and asynchronous ScheduleManager operations
against the live Postgres service.

**Result:** The sync path created Agent, Team, and Workflow schedules; returned
two rows on `page=1` and one on `page=2`; persisted a `cron_expr` update;
recomputed `next_run_at` on enable; and caught cron, timezone, and
duplicate-name errors. The real `AsyncPostgresDb` path created, listed,
fetched, disabled, updated, enabled, paged history, and deleted schedule
`74e97331-adf2-4c36-91ab-ab9ac4546431`.

---

### scheduler_tools_agent.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the SchedulerTools AgentOS and asked the live
`gpt-5.5` agent to create a schedule using configured defaults.

**Result:** `GET /health` returned `ok`; `GET /config` returned
`scheduler-tools-agent-os` and `scheduler-tools-agent`. Agent run
`14cb4052-6483-4745-857a-548ca08e13c9` called the narrowed SchedulerTools
create schema once. Stored schedule `4ea2e491-a874-4abf-a5b6-0c8f28fbd8af`
had cron `0 9 * * *`, timezone `UTC`, endpoint
`/agents/scheduler-tools-agent/runs`, and the exact configured default payload.

---

### schedule_eval_suite.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the Postgres-backed AgentOS poller with the
`nightly-math-quality` suite registered and ran the checked-in observer through
a naturally due minute.

**Result:** The poller claimed the one-minute schedule
`e23b6bbe-6138-403f-877a-1776da61156e` at the next minute. Schedule run
`sr_01795769763012585000_b92b590e-47b1-4851-b375-a3253d683235` ended `success`
with no error, and its `run_id` `e4799102-ca13-42c2-a03c-959cc44d3a56` read
back from `GET /eval-runs/{run_id}` as a suite run with PASS, 2 of 2 cases
passed.

---

## Validation

- All five runnable files completed with exit status 0.
- The three scheduler-enabled apps (`01`, `04`, `05`) shut down cleanly with
  no stranded listener.
- Targeted Ruff format and check passed.
- Python compilation and `git diff --check` passed.

## Offline verification, 2026-12-24

The checks used temporary SQLite adapters, real schedule managers, mocked HTTP and intercepted server startup. PostgreSQL, live model calls and real cron dispatch remain untested.

### run_in_agentos.py

**Status:** PASS (offline)

**Description:** Exercised seed, shutdown and the observer with simulated success and failure.

**Result:** The server cleaned up its own schedule and refused to seed a populated table. The existing row survived.

---

### rest_api.py

**Status:** PASS (offline)

**Description:** Simulated the REST lifecycle with two history pages and an injected trigger failure.

**Result:** Both paths removed only the new ID and preserved an earlier schedule.

---

### manage_with_python.py

**Status:** PASS (offline)

**Description:** Ran both manager APIs twice with another owner’s same-name record present. Injected a sync update failure.

**Result:** The three validation errors, pagination and timing changes were observed. Only the other owner’s record remained after each check.

---

### scheduler_tools_agent.py

**Status:** PASS (offline)

**Description:** Exercised the actual creation tool and simulated the HTTP client.

**Result:** Only create_schedule was exposed. The endpoint and payload matched. Cleanup preserved prior records on success and on a timezone mismatch.

---

### schedule_eval_suite.py

**Status:** PASS (offline)

**Description:** Checked seed, shutdown and simulated suite history.

**Result:** A prior row stopped seeding. The observer printed a passing suite summary and raised on a failed run without an eval ID.

---

### run_in_agentos.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/12_scheduler/run_in_agentos.py` with SQLite substituted for PostgreSQL and the server listener intercepted in both environments.

**Result:** Both modes ran twice. Default startup left the table empty. Recurring mode created one minute schedule and removed it on interruption. Both refused an unrelated schedule. The observer handled success, absent schedule, failure and timeout using simulated HTTP history. No live polling or paid calls.

---

### rest_api.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/05_agent_os/12_scheduler/rest_api.py` against the schedules router on SQLite with simulated executor responses in both environments.

**Result:** Two independent greetings each produced a single successful history row. A failed execution surfaced its status and all three schedules were removed. A separate two-page history regression and 47 other scheduler router tests passed in development.

---

### preview_schedule.py

**Status:** PASS (local, 2026-12-25)

**Description:** Create, update and read back a disabled weekday schedule twice.

**Result:** Both fresh SQLite runs showed the new 08:30 London cron, disabled state and zero executions. No worker or agent ran. Verified with the development and demo interpreters with external connections blocked.

---
