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

Run [compare_versions.py](compare_versions.py) offline to compare the same posted
suite against a published Studio agent and a draft. The top-level `version` on
`POST /eval-suites` pins the target. Omit it for a code agent or the current
published version. Drafts require preview access. The comparison reads the two
saved runs without publishing or changing the live agent.

For a multi-turn comparison, use a fresh `session_id` for each target. The
comparison endpoint rejects posted runs that reuse a session across targets
or group turns differently, including when middleware sets the session.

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
