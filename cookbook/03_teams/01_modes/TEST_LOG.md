# Choose a team mode checks

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

See [coordinate](coordinate/TEST_LOG.md), [route](route/TEST_LOG.md), [broadcast](broadcast/TEST_LOG.md) and [tasks](tasks/TEST_LOG.md) for the other modes.

### tasks/live_task_list.py

**Status:** PASS (offline)

**Description:** Maintain a live task list from creation and status events.

`python cookbook/03_teams/01_modes/tasks/live_task_list.py`

**Result:** Three task IDs moved from pending through in progress to completed. The snapshot showed three completed tasks. A simulated provider failure raised a runtime error.

## Earlier checks

The 2026-02-15 run of earlier versions had four completions and fifteen 30-second timeouts. These offline checks exercise revised scripts and do not establish live latency.
