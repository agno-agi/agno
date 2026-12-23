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

- Give each case a unique name; an `EvalSuite` rejects duplicates. Set shared
  checks on the suite and specific checks on the case. Scorer names default to
  class names. Give repeated types distinct names, such as
  `OutputScorer(name="link", required=["/returns"])`.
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

Cases are compared by name. A case whose question differs between the two runs
is reported as `changed` and left out of `summary.comparable`. If you change a
case's checks, rename the case so the comparison does not pair the old and new
versions.

## Compare saved files offline

Use `python history.py --compare before.json after.json` in the knowledge
example, adding `--suite ID` for files containing multiple evaluations.
In Python use `candidate.compare(baseline)` or pass the two loaded JSON
objects to `agno.eval.comparison.compare_saved(candidate, baseline)`.
Neither path invokes search, agents or judges.

A filtered run is marked as a sample. Compare pass counts only over comparable
questions. Timing pairs require two passes and two complete streams. Each
measurement reports its own pair count. The delta column is candidate minus
baseline per question.
Inspect `comparison.cases` or add `-v` to investigate individual changes.
