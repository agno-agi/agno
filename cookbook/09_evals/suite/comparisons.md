# Compare two runs of an eval suite

Change a prompt, run the same questions again and open the regressions first.
[compare_agents.py](compare_agents.py) changes the instructions on a returns agent
and checks both the return window and the link in each answer.

```python
from agno.eval import Case, EvalSuite
from agno.scorer import OutputScorer

suite = EvalSuite(
    id="returns",
    agent=original,
    cases=[
        Case("deadline", "How long can I keep a lamp before returning it?", tags=["smoke"]),
        Case("shipping", "Where can I find the return instructions?"),
    ],
    scorers=[
        OutputScorer(name="window", required=["30 days"]),
        OutputScorer(name="link", required=["/returns"]),
    ],
)

baseline = suite.run()
candidate = suite.run(agent=revised)
report = candidate.compare(baseline)
for row in report.cases:
    if row.outcome == "regressed":
        print(row.name, row.baseline.output, row.candidate.output)
        for check in row.scorers:
            print(check.name, check.delta, check.candidate.reason)
```

Use `await suite.arun(team=other_team, tag="smoke")` in an async application.
Both methods take one optional target and the same `name` and `tag` selectors.
Each case gets a fresh session unless you set `session_id`. Overrides last one
run. Comparing results runs no tools, agents or judges. Use
`report.model_dump_json(indent=2)` to save the comparison.

## Cases and checks

- Give each case a unique, stable name. Set the target on the suite or on
  standalone cases. A suite can also receive its only target at execution time.
- Set `criteria` to ask a judge for a verdict. A `GroundednessScorer` or a
  `JudgeScorer(use_case_criteria=True, ...)` grades those criteria itself.
  Only one judge can handle them. For the built-in judge, set
  `judge_model="openai:gpt-6.1-terra"` on the suite or case to choose a model.
  Leave criteria and judges out for deterministic checks.
- Use `scorers=[check]` for one check. The old singular `scorer=` is gone.
  Checks default to their class name. Use `name=` for distinct checks of the
  same type. Names must be unique within the effective case. `criteria` and
  `reliability` identify the corresponding built-in checks when present.
- Suite checks apply to every case. Use a separate suite or put checks on the
  relevant cases when they vary. The `inherit_scorers` flag is gone.
  `short_circuit=True` skips subsequent checks on failure and records why.
  `expected` passes reference data to scorers. `expected_tool_calls` checks
  tool names including calls by team members.
- `select()` returns the original case definitions. Use `suite.run(tag="smoke")`
  for a subset that keeps the suite configuration and records which cases were filtered.

## Migrating existing suites

If you previously wrapped `release_suite.select(...)` in a new suite, copy the
suite settings explicitly. This keeps its target, checks and user settings.
Give the subset its own ID when you want a separate history.

```python
from dataclasses import replace

product_suite = replace(
    release_suite,
    id="docs-agent",
    name="Docs Agent",
    cases=release_suite.select(tag="product"),
)
```

For cases that used `inherit_scorers=False`, remove that flag and put the
shared checks on just the cases that need them. For example, an answer can
check citations and a tool budget while a separate case grades only follow-ups.

```python
budget = OutputScorer(name="tool-budget", max_tool_calls=8)
answer = Case("overview", "What is Agno?", scorers=[budget, citations])
followups = Case("followups", "What can teams do?", scorers=[OutputScorer(min_followups=3)])
```

Standalone team smoke cases still work with `cli([health])`. Keep the team on
the case if you run it this way.

```python
health = Case(
    "health",
    "Run diagnostics and report any issues.",
    team=agent_os.manager,
    criteria="Describe any problems the diagnostics found.",
    expected_tool_calls=("run_diagnostics",),
)
```

## AgentOS polling contract

Register the suite in code with `AgentOS(agents=[original], db=db, evals=[suite])`.
Keep the suite ID stable across deployments. The registered target runs on a
request-local copy. The HTTP body cannot select a different target.

1. Discover suites and cases with `GET /eval-suites`. An empty history is fine.
2. Start the first run with `POST /eval-suites/returns/runs?background=true`
   and body `{}`. The 202 response contains `id`. Poll `GET /eval-runs/{id}`
   while `eval_data.summary.status` is `RUNNING`. Read `completed` and `total`
   from that summary. Completed cases appear in `eval_data.cases`.
3. List eligible baselines with `GET /eval-runs?suite_id=returns&eval_types=suite`.
   Keep `PASS` and `FAIL`. The optional `status` filter takes one value per request.
   `page` and `limit` apply after filtering. A failed quality check can make a useful baseline.
4. After deploying a change, POST to the same URL with
   `{"baseline_run_id":"base"}`. Optional fields are `tag`, `case_name` and
   `default_timeout` in seconds. Omit `background=true` to wait for the final report.
5. Poll `GET /eval-runs/{candidate_run_id}/comparison` while `summary.status`
   is `RUNNING`. Stop on `PASS`, `FAIL`, `ERROR` or `CANCELLED`. To inspect
   a different pair, append `?baseline_run_id=other`. This also works on a run
   started without a baseline. Neither record changes.

```python
candidate = await client.run_eval_suite(
    suite_id="returns", baseline_run_id=baseline.id, background=True
)
report = await client.get_eval_run_comparison(candidate.id)
```

Here `baseline` is a saved AgentOS run. Use the same `db_id` and `table` query
parameters or client arguments for listing, starting and polling. A table
requires its database ID. Each comparison reads both records with `evals:read`
and the caller's data scope. Starting a run also requires `evals:write` and
permission to run the registered target. Missing or inaccessible records return
404. A missing grant returns 403. An unfinished baseline, a different suite,
a self-comparison or a missing baseline selection returns 400.

The candidate stores `eval_input.baseline_run_id`, `eval_data.manifest` and
`eval_data.comparison` (the compact summary). Baseline answers stay in the
original run. If the baseline becomes inaccessible, ordinary run responses omit
its reference and summary. Reading a comparison requires no registered suite.

### Running response

These examples omit optional fields and shorten IDs.

```json
{
  "suite_id": "returns",
  "candidate_run_id": "new",
  "baseline_run_id": "base",
  "summary": {
    "status": "RUNNING", "completed": 1, "total": 2, "baseline_total": 2,
    "comparable": 1, "baseline_passed": 1, "candidate_passed": 0,
    "pass_rate_delta": -1.0, "counts": {"regressed": 1, "pending": 1}
  },
  "cases": [
    {
      "name": "deadline", "outcome": "regressed",
      "baseline": {"status": "PASS", "output": "30 days. See /returns."},
      "candidate": {"status": "FAIL", "output": "30 days."},
      "scorers": [
        {"name": "link", "baseline": {"status": "PASS", "value": 1},
         "candidate": {"status": "FAIL", "value": 0, "reason": "missing /returns"}, "delta": -1}
      ]
    },
    {
      "name": "shipping", "outcome": "pending",
      "baseline": {"status": "PASS"}, "candidate": {"status": "PENDING"},
      "scorers": [{"name": "link", "baseline": {"status": "PASS", "value": 1}, "candidate": null, "delta": null}]
    }
  ]
}
```

### Completed response

```json
{
  "suite_id": "returns",
  "candidate_run_id": "new",
  "baseline_run_id": "base",
  "summary": {
    "status": "FAIL", "completed": 2, "total": 2, "baseline_total": 2,
    "comparable": 2, "baseline_passed": 2, "candidate_passed": 1,
    "pass_rate_delta": -0.5, "counts": {"regressed": 1, "unchanged": 1}
  },
  "cases": [
    {
      "name": "deadline", "outcome": "regressed",
      "baseline": {"status": "PASS", "output": "30 days. See /returns."},
      "candidate": {"status": "FAIL", "output": "30 days."},
      "scorers": [
        {"name": "link", "baseline": {"status": "PASS", "value": 1},
         "candidate": {"status": "FAIL", "value": 0, "reason": "missing /returns"}, "delta": -1}
      ]
    },
    {
      "name": "shipping", "outcome": "unchanged",
      "baseline": {"status": "PASS"}, "candidate": {"status": "PASS"},
      "scorers": [{"name": "link", "baseline": {"status": "PASS", "value": 1},
                   "candidate": {"status": "PASS", "value": 1}, "delta": 0}]
    }
  ]
}
```

## How to read the numbers

Agno aligns by suite ID, case name and scorer name. The case fingerprint
covers the question, reference, rubric and grading configuration. Changing the
target model or prompt keeps the same question comparable. The manifest records
a separate fingerprint for static target instructions. If they change while a
durable run is waiting or retrying, start a new run so the answers come from
one version. Dynamic prompts have no static fingerprint. Rows with a changed
definition are marked `changed`. Older runs without a manifest or checks without
a stable fingerprint report `insufficient_evidence`. Custom scorers can implement
`digest()` to return a stable string covering their grading rules. A code
scorer uses source and threshold, so give a changed closure a new name.

Only `improved`, `regressed` and `unchanged` contribute to `comparable`.
The pass-rate delta is candidate passes minus baseline passes divided by
that count. A change from 100% to 50% is -0.5. No pairs means a null delta.
Scorer, duration and cost deltas are candidate minus baseline when both
measurements exist. A verdict can stay unchanged while a scorer moves.
Use the recorded session, run and trace IDs to investigate.

`pending`, `skipped`, `error`, `cancelled`, `added`, `removed` and `filtered`
describe coverage or execution. Counts cover the union of selected names.
`total` counts candidate selections. `completed` counts returned case results,
including execution errors and excluding skipped cases.
