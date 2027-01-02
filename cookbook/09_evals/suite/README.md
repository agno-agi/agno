# Eval Suite Cookbooks

Start with [suite_basic.py](suite_basic.py). Give each `Case` a question and
the criteria for a good answer. Set the agent once on the `EvalSuite`.

```python
from agno.eval import Case, EvalSuite

cases = [
    Case("overview", "What is Agno?", criteria="Explain what developers can build with Agno."),
    Case("first-agent", "How do I build an agent?", criteria="Give a working Python example."),
]
suite = EvalSuite(id="docs", agent=docs_agent, cases=cases)
baseline = suite.run()
candidate = suite.run(agent=revised_agent)
comparison = candidate.compare(baseline)
```

Try [compare_agents.py](compare_agents.py) to see which answers changed after a prompt edit.
Run it with `--list` to preview the cases offline. A full run uses four model calls
and checks the answers locally. See [Comparing suite runs](comparisons.md) for
the Python API and saved reports.

## Files

- `suite_basic.py` - Two cases (judge + reliability checks) run through the built-in `cli()`.
- `suite_team_scoring.py` - A Team run through the suite (the leader delegates to a calculator member and a writer member); reliability sees the members' tool calls, and every answer is graded by a numeric 1-10 judge.
- `suite_session.py` - Cases that pass `session_state` and `user_id` to the run, and a case that continues a session (`session_id`) whose earlier turn runs in its `setup` hook, to check a two-turn booking conversation; the last case sends an image with its turn by giving a `Message` as the input.
- `suite_agent_os.py` - An `EvalSuite` registered on AgentOS: list it with `GET /eval-suites`, run it with `POST /eval-suites/{id}/runs`, and read the pass rate back from `GET /eval-runs?eval_types=suite`.

## Usage

```bash
python cookbook/09_evals/suite/suite_basic.py                 # run all cases
python cookbook/09_evals/suite/suite_basic.py --list          # list cases without running
python cookbook/09_evals/suite/suite_basic.py --tag smoke     # run a tagged subset
python cookbook/09_evals/suite/suite_basic.py --name factorial_uses_calculator
python cookbook/09_evals/suite/suite_basic.py --json-output tmp/evals.json
python cookbook/09_evals/suite/suite_basic.py -v              # full run panels per case
python cookbook/09_evals/suite/suite_agent_os.py              # serve the suite on AgentOS
```

Pin a case's `session_id` only to share one conversation across cases. On AgentOS a pinned session belongs to the first user who writes to it, as on the run routes; leave it unset for a fresh session per run.

For programmatic use (CI workflows, embedding), call `run_cases(suite)` or `await arun_cases(suite)` instead and read `SuiteResult.to_dict()` - the runner does no console I/O.

## Mock actions

Run `python mock_tools.py --list` here. Omit `--list` for a live model run.
The agent searches a real local order table and receives a simulated ticket or
a failed ToolResult. A case overrides suite responses by name. Empty mappings
retain all inherited mocks. Even None is a response. To enable the real tool,
declare a separate suite without that mock. With `allow_unmocked_tools=False`
any unmocked tool call fails the case before the tool runs, so a misspelled mock
name cannot reach the real tool. Team delegation and task tools stay allowed.
A case can override that flag explicitly. It never removes a named mock.

Mocks apply by exact registered name across the local agent, team and delegated
members during the streamed run. Async tasks and framework tool workers inherit
the case context. Parallel production requests keep their own context. Schemas,
admission, hooks, output validation and normal tool history remain in place.
Mocked calls bypass the tool cache. Each attempt gets a fresh static value or
calls a sync or async function with validated model arguments. Keep callbacks
stateless or supply your own concurrency control. See `CaseResult.mocked_tools`
for intercepted names including retries. Register mocks in Python on AgentOS.
HTTP requests cannot configure them.

This is not a sandbox. Setup, teardown, hooks, custom threads, direct function
calls, retrieval, unmocked tools and session persistence can have side effects.
Use fresh sessions. Policy inside an arbitrary tool body cannot run under a
mock. Move admission checks to a hook. Framework permission-decorated tools
cannot be mocked. Provider-hosted tools, remote runs and calls requiring
confirmation, user input or external execution are unsupported under mocks.
The runner does not approve or resume them. A timeout cannot stop synchronous
work already running in a worker.

### Existing cases

Existing positional calls and `Case(..., scorer=check, expected=value)` still work.
Use `scorers=[...]` for multiple checks. Shared checks run first, followed by
case checks and then the single `scorer` when supplied. Use distinct names for
checks on the same case. `select()` returns the original case definitions.
Use `suite.run(tag="smoke")` for a sample that keeps the target and defaults.

### Save a suite in the database

Run `python cookbook/09_evals/suite/saved_suite.py` offline. A local model calls
a read-only order tool. The example saves a check, runs it, edits the question
and reads the exact original check from the completed run.

- `POST /saved-eval-suites` saves a name and cases in PostgreSQL or SQLite.
  Use synthetic or sanitized inputs. Give related turns the same `conversation`
  label to run them in order in a fresh session. Optional `sources` document
  the reference material for maintainers.
- `GET /saved-eval-suites` lists summaries. Read the cases and current revision
  with `GET /saved-eval-suites/{id}`.
- `POST /saved-eval-suites/{id}/runs` accepts a revision and one `agent_id` or
  `team_id`. The response is a normal eval run. It includes the definition
  and revision in `eval_input`. Add `?background=true` for long suites and
  poll `GET /eval-runs/{id}` using the ID from the 202 response.
  Set `tag` or `case_name` in the run body to select cases. A selected follow-up
  also runs all earlier turns in its conversation. Omitted cases stay out of
  comparisons with the full suite.
  Executing a suite requires `evals:read`,
  `evals:write` and permission to run the target.
- Replace the full definition with `PUT` or remove it with `DELETE` at
  `/saved-eval-suites/{id}?expected_revision=1`. Stale edits and runs return
  HTTP 409. Historical runs retain their own snapshots.

Use a test deployment with safe tools and isolated data. A fresh session
does not prevent the target from writing memories or calling external tools.
AgentOSClient offers `create_saved_eval_suite`, `list_saved_eval_suites`,
`get_saved_eval_suite`, `update_saved_eval_suite`, `delete_saved_eval_suite`
and `run_saved_eval_suite`. Append `_sync` for the synchronous methods.

With an AgentOS server running, use the Python client to rerun a saved suite.
The server assigns fresh sessions on each run.

```python
import asyncio

from agno.client import AgentOSClient


async def rerun(suite_id: str, agent_id: str):
    client = AgentOSClient(base_url="http://localhost:7777")
    suite = await client.get_saved_eval_suite(suite_id)
    run = await client.run_saved_eval_suite(
        suite.id, revision=suite.revision, agent_id=agent_id, background=True
    )
    while run.eval_data["summary"]["status"] == "RUNNING":
        await asyncio.sleep(1)
        run = await client.get_eval_run(run.id)
    return run
```

For a saved run, `eval_input.suite_id` identifies the saved suite and
`eval_input.suite_revision` identifies the checks it ran. To repeat that
revision, pass those values and the target to `run_saved_eval_suite`.
If the suite has since changed, review the latest definition before rerunning.

Compare two runs of the same suite with
`await client.get_eval_run_comparison(candidate.id, baseline_run_id=baseline.id)`.
A suite rename or a change to tags or sources keeps the cases comparable.
A different question, check or earlier prompt in the conversation
marks the affected case as `changed` and excludes it from the pass rate delta.
Reordering expected tools or adjusting a timeout preserves comparisons.
An actual timeout still counts as an error.

A schedule can post the same run body to the saved suite run endpoint. The
scheduler records the eval run ID and marks the schedule run failed if the
checks fail. With user isolation enabled, schedule your own suite. You need
`schedules:write`, `evals:read`, `evals:write` and run access to the target.

Schedules pin the suite revision. After any edit, including a rename, firings
return HTTP 409 until you review the changes and update the schedule. Send
`PATCH /schedules/{schedule_id}` with the full run payload, for example
`{"payload": {"agent_id": "assistant", "revision": 2}}`. Keep any selectors
or target version you want to use.
