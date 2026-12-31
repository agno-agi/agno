# Evaluate a set of cases

From the repository root, use the [demo environment](../README.md#try-it-offline). Preview the cases without a key.

```bash
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --list
```

Set `OPENAI_API_KEY` before running cases. The agent and judge can both make paid calls. Try `--tag smoke` to run just the calculator case. Check the tool calls as well as the judge’s verdict.

[math_tutor.py](math_tutor.py) gives each `Case` a question and criteria for
a good answer. Run the calculator case first. Check that the recorded tool
is `factorial` and that the answer includes 3628800.

## Compare a prompt change

[compare_agents.py](compare_agents.py) uses the same two requirements as the
[quickstart](../00_quickstart/). Preview the cases without making a model call.

```bash
.venvs/demo/bin/python cookbook/20_evals/06_suites/compare_agents.py --list
```

Omit `--list` to make four paid calls. Each agent answers the same two questions.
The checks for `30 days` and `/returns` run locally. Inspect the change in each
score. See [Comparing suite runs](comparisons.md) for saved reports.

## Files

| Example | What to look for |
| --- | --- |
| [Math tutor](math_tutor.py) | Check the answer and calculator use. |
| [Team scoring](suite_team_scoring.py) | The judge grades the answer and the reliability check sees the members' tool calls. |
| [Booking session](suite_session.py) | Reuse an earlier turn to book the chosen slot. Set `INCLUDE_VENUE_IMAGE=1` to include a fourth case that sends a remote image URL to the model. |
| [AgentOS](suite_agent_os.py) | List a suite, run a case and inspect the saved pass rate. |

## Usage

```bash
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py                 # run all cases
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --list          # list cases without running
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --tag smoke     # run a tagged subset
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --name factorial_uses_calculator
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py --json-output tmp/evals.json
.venvs/demo/bin/python cookbook/20_evals/06_suites/math_tutor.py -v              # full run panels per case
.venvs/demo/bin/python cookbook/20_evals/06_suites/suite_agent_os.py              # serve the suite on AgentOS
```

The local server listens on `127.0.0.1:7777` and writes to `tmp/evals/agentos.db`. Keep it local. With the server running, list the suite, run the paid smoke case and inspect the saved result from another terminal.

```bash
curl http://127.0.0.1:7777/eval-suites
curl -X POST http://127.0.0.1:7777/eval-suites/math-tutor-quality/runs -H 'Content-Type: application/json' -d '{"tag":"smoke"}'
curl 'http://127.0.0.1:7777/eval-runs?eval_types=suite'
```

To run in the background, append `?background=true` to the POST URL. Use the returned ID in `GET /eval-runs/{id}`. Stop the server with Ctrl+C.

Pin a case's `session_id` only to share one conversation across cases. On AgentOS a pinned session belongs to the first user who writes to it, as on the run routes; leave it unset for a fresh session per run.

For programmatic use (CI workflows, embedding), call `run_cases(suite)` or `await arun_cases(suite)` instead and read `SuiteResult.to_dict()` - the runner does no console I/O.

## Mock actions

Run `.venvs/demo/bin/python cookbook/20_evals/06_suites/mock_tools.py --list` from the repository root. Omit `--list` for a live model run.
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

## Measure a streamed answer

[Add metrics](suite_metrics.py) to the same calculator cases from [math_tutor.py](math_tutor.py). Keep both files together. From the repository root, list the cases without calling a model.

```bash
uv pip install -e 'libs/agno[openai]'
python cookbook/20_evals/06_suites/suite_metrics.py --list
```

Set `OPENAI_API_KEY` to run a case. Both the tutor and judge can make paid requests. Use a new report path to keep earlier measurements.

```bash
python cookbook/20_evals/06_suites/suite_metrics.py --tag smoke --json-output tmp/math-smoke.json
```

Check the factorial answer and the three-call limit. The report shows time to first text, tool usage and cost where pricing is available. Remove `--tag smoke` to include the interest question. A single sample has the same median and 95th percentile.
