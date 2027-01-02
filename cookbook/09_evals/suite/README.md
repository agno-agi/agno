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

## Repeat a selection

Use the same cases in each run to see how often an answer passes. Try the
[offline example](../knowledge/repeated_runs.py) from the repository root.

```bash
python cookbook/09_evals/knowledge/repeated_runs.py --repeat 3 --json-output before.json
STABLE=1 python cookbook/09_evals/knowledge/repeated_runs.py --repeat 3 --json-output after.json
python cookbook/09_evals/knowledge/repeated_runs.py --suite history-answers --compare before.json after.json
```

The first command exits 1 on purpose. The second answer omits a setting.
The search also puts the right guide second once. HitRate@1 averages 0.667,
above the 0.6 minimum, but the second run scores zero. **Every full run
must meet its own thresholds.** Pooled measurements describe the observations
across runs. A partial selection still skips dataset thresholds.

For a project that registers its suites with `cli()`, run
`python -m evals --suite docs-agent-release --repeat 3`. Combine `--name`
and `--tag` to narrow the selection. Use `--list` to check it offline.
A single search suite also accepts `--limit` and `--workers`. The same
sample runs in every round. Only searches within a round run concurrently.

```python
from agno.eval import run_evals

before = suite.run(repeat=3, tag="smoke")
after = suite.run(repeat=3, tag="smoke", agent=revised_agent)
print(after.aggregate["pass_rate"])
for case in after.aggregate["cases"]:
    print(case["name"], case["outcomes"], case["classification"])
print(after.compare(before).summary.pass_rate_delta)

# Run a SearchEval on its own or together with the answers.
sample = search.run(repeat=3, limit=10, workers=2)
reports = run_evals([search, suite], repeat=3)
```

Use `await suite.arun(...)`, `await search.arun(...)` or `await arun_evals(...)`
in an event loop. `run_cases` and `arun_cases` also accept `repeat`. The default
of 1 preserves the original result types, JSON and explicit session IDs.
Larger counts return a `RepeatedResult` per evaluation. Its `runs` contain
the original results in order. Read `measurements` for pooled metrics or
`to_dict()` for the complete report. Grouped reports keep each result under
`evaluations[suite_id]` in JSON and `results[suite_id]` in Python.

Each independent case gets a fresh session. Within one suite and round,
turns share history when they use the same target instance, user and explicit
`session_id`. To seed history, accept `session_id` in your setup hook. Repeated
runs supply the fresh ID even when the parameter has a default. A single
run preserves the default. Stored history for a pinned ID is never loaded by
a repeated run. The CLI warns once for each pinned conversation whose first
selected turn lacks a setup hook accepting `session_id`. The aggregate marks
each remapped case with `session_remapped`. A suite-wide setup hook has no
case session ID. Use `result.session_id` for cleanup as in
[suite_session.py](suite_session.py).
Case setup runs on every attempt. Teardown runs whenever setup completed,
including after timeouts. A CLI setup hook runs once per round. External
state and tools can still have side effects. Use fixtures or mocks as needed.
The CLI shows the completed case count within each round, including searches.

### Read the report

- A case that both passes and fails is inconsistent. Errors and skipped
  executions have their own counts. Pass rate divides passes by planned
  executions, so a cancelled run cannot inflate it. There are no automatic
  evaluation retries. Cancellation stops subsequent rounds.
- For search, a hit means an expected result appeared anywhere in the list,
  or the list was empty for an expected-empty query. The configured metrics
  determine the search verdict. The report flags any change in ranked IDs.
- Exit codes are 0 for pass, 1 for failed checks or thresholds and 2 for
  execution errors. A full search retains its configured `ErrorRate` allowance.
  Each search error remains visible even when it falls within that allowance.
- Latency percentiles use individual observations. Reader, judge and total
  costs show the known subtotal and mean over priced executions, with coverage.
  Missing prices remain unknown. Use `--verbose` for every case and round.

Saved comparisons match the suite and case name, falling back to query text
for unnamed searches. They compare per-case rates across two repeated reports,
even when the repetition counts differ. The summary delta is the mean change
across comparable cases. Pass counts require every round to pass. Errors,
skips, changed questions, changed checks and changed retrieval labels are
excluded. Adding or removing a case setup hook changes the comparison for
that turn and its follow-ups, as does a change to session state. If an earlier
turn errored or was skipped, the comparison skips dependent follow-ups and
preserves their individual results. A completed
turn that failed a check still contributes history. Rate changes describe
the observed samples and can be noisy when there are few repetitions.

Search comparisons require the same identifier field and deduplication
setting. A callable `match_on` cannot be verified from a saved report and
is excluded from paired results. This also applies to callable dependencies
and tool mocks. The comparison labels these pairs `skipped` and explains
why in the terminal and in the affected side’s `exclusion_reason` in JSON.
For custom scorers, provide a stable `digest()` or use a dataclass with
JSON-serializable settings. Use a new case name when you change an existing
setup hook’s behavior, an external fixture or a value captured by a callback.
Compare two single runs as before, or select an individual run from `runs`
in Python.

Search records the validation corpus revision when available. Use
`metadata={"corpus_revision": revision}` on `SearchEval` to identify the index
serving queries. You can also pass metadata to `run_evals` or `cli`. During
repetition, a metadata callback runs after setup in each round. The report
keeps metadata from the first successful setup and metadata lookup. A change in
the corpus, index or an observed page revision invalidates pooled ranking
metrics. Comparisons reject conflicting revisions. With no revision on either
side, verify the corpus independently. Listing and comparison do not invoke
setup, search, models or scorers.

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
  and revision in `eval_input`. Executing a suite requires `evals:read`,
  `evals:write` and permission to run the target.
- Replace the full definition with `PUT` or remove it with `DELETE` at
  `/saved-eval-suites/{id}?expected_revision=1`. Stale edits and runs return
  HTTP 409. Historical runs retain their own snapshots.

Use a test deployment with safe tools and isolated data. A fresh session
does not prevent the target from writing memories or calling external tools.
AgentOSClient offers `create_saved_eval_suite`, `list_saved_eval_suites`,
`get_saved_eval_suite`, `update_saved_eval_suite`, `delete_saved_eval_suite`
and `run_saved_eval_suite`. Append `_sync` for the synchronous methods.
