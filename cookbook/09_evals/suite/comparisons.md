# Compare two runs of an eval suite

[compare_agents.py](compare_agents.py) changes a returns agent’s instructions
and checks the return window and link in each answer.

```python
baseline = suite.run()
candidate = suite.run(agent=revised)
report = candidate.compare(baseline)

for row in report.cases:
    if row.outcome == "regressed":
        print(row.name, row.baseline.output, row.candidate.output)
```

Use `await suite.arun(...)` for async execution. Both methods accept an
`agent` or `team` override for one run. Filter with `tag` or `name`. Each case
gets a fresh session unless you set `session_id`. Use `suite.select(tag="smoke")`
to reuse the original case definitions without binding the target or shared checks.

## Cases and checks

- Give each case a unique name. Set shared checks on the suite and specific
  checks on the case. Scorer names default to class names. Give repeated types
  distinct names, such as `OutputScorer(name="link", required=["/returns"])`.
- Use `criteria` for one judge verdict. `GroundednessScorer` and
  `JudgeScorer(use_case_criteria=True)` handle the criteria themselves.
  For deterministic checks, omit criteria and judges.
- `expected` supplies reference data. `expected_tool_calls` includes team member
  calls. `short_circuit=True` skips remaining checks after a failure.

## Reading a comparison

Regressions come first. Cases match by suite ID and case name, checks by scorer
name. Only `improved`, `regressed` and `unchanged` pairs contribute to
`summary.comparable`. Deltas are candidate minus baseline. The pass-rate delta
is the difference in passes divided by comparable pairs. Missing deltas are null.

A prompt or model change on the target stays comparable. Changing the question,
reference, rubric or grading rules yields `changed`. Missing fingerprints yield
`insufficient_evidence`. Custom scorers can provide a stable `digest()`.
Code scorers hash source and threshold, so rename a check if its closure changes.

## AgentOS

Register `AgentOS(agents=[original], db=db, evals=[suite])`. Keep the same suite
ID across deployments and use the same `db_id` and `table` on each request.

1. Discover suites with `GET /eval-suites`. Start the first run with
   `POST /eval-suites/returns/runs?background=true` and `{}`. Poll
   `GET /eval-runs/{id}` while `eval_data.summary.status` is `RUNNING`.
2. List baselines with `GET /eval-runs?suite_id=returns&eval_types=suite`.
   Choose a `PASS`, `FAIL` or `SAMPLE` run. Comparisons involving a sample stay marked as samples.
3. Repeat the POST with `{"baseline_run_id":"base"}`. Poll
   `GET /eval-runs/{id}/comparison` for `summary.completed` and `summary.total`.
   Stop when `summary.status` is `PASS`, `FAIL`, `SAMPLE`, `ERROR` or `CANCELLED`.
   Append `?baseline_run_id=other` to compare existing runs without changing them.

```python
candidate = await client.run_eval_suite(
    suite_id="returns", baseline_run_id=baseline.id, background=True
)
report = await client.get_eval_run_comparison(candidate.id)
```

After each completed case, read eval_data.measurements, by_tag, coverage and
spend from the saved run. The same case records include retrieval, timing and
usage. A live or aborted run gives observations without threshold verdicts.
Registered suites use built-in metrics so checkpoints can be restored without
loading application code. A retry keeps the original run ID and finished cases.

Starting a run requires `evals:write` and target run permission. Comparing
requires `evals:read` and access to both records. The candidate stores
`eval_input.baseline_run_id` and `eval_data.comparison` (the summary).
Both are hidden if the baseline becomes inaccessible. Detailed rows come
from the original records without running agents, tools or judges.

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

## Compare saved files offline

Use `python history.py --compare before.json after.json` in the knowledge
example, adding `--suite ID` for files containing multiple evaluations.
In Python use `candidate.compare(baseline)` or pass the two loaded JSON
objects to `agno.eval.comparison.compare_saved(candidate, baseline)`.
Neither path invokes search, agents or judges.

Review changed settings and excluded cases first. A change to the rubric or
retrieval labels excludes the case. Changed page revisions, coverage and tool
recovery stay visible alongside the outcome. A filtered run is marked as a
sample. Compare pass counts only over comparable questions. Timing pairs
require two passes and two complete streams. Each measurement reports its
own pair count. The delta column summarizes candidate minus baseline per
question, so the p95 delta may differ from the difference between two p95s.
Inspect `comparison.cases` or add `-v` to investigate individual changes.
