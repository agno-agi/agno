# Environments

How often does the agent get the same task right? Run several independent
attempts per task, score the results and inspect where they disagree.

## Start without a model

With `agno` installed, run the [quickstart](00_quickstart/) from the repository
root. This reads four saved attempts and needs no API key.

```bash
python cookbook/22_environments/00_quickstart/inspect_rollouts.py
```

Three attempts passed. The `total` task passed twice, while `cartons` passed
once and failed once. Try [exporting the one passing answer](10_export_sft/)
from that mixed task. Both examples use [the same sample](data/sample_rollouts.json).

## Run an agent

Use the [demo environment](../../scripts/demo_setup.sh) with `openai` installed
and set `OPENAI_API_KEY`. The following command makes 16 paid attempts.
A tool call or a separate judge can add more requests in later examples.

```bash
.venvs/demo/bin/python cookbook/22_environments/00_quickstart/first_environment.py
```

The two tasks have different levels of difficulty. Change `k=8` to `k=2`
to try a shorter run. Compare the number of scored attempts with the total
before interpreting the pass rate. A provider error can leave an attempt
unscored. Live results depend on the model and sampling settings.

## Explore the chapter

### Verification basics

- [01 First environment](01_first_environment/) — create an `Environment`, run several
  isolated attempts, and read the grid and `summary()`.
- [02 Task sets](02_task_sets/) — declare tasks inline, load strict JSONL, and
  select metadata-defined slices without changing environment identity.
- [03 Code scorer](03_code_scorer/) — verify typed outputs with Boolean, graded,
  and explicit `Score` results.
- [04 Judge scorer](04_judge_scorer/) — grade criteria that code cannot express
  with binary and numeric rubrics.
- [05 Tool call scorer](05_tool_call_scorer/) — require clean tool executions,
  exact arguments, and no unexpected tools.
- [06 Learning zone](06_learning_zone/) — surface the partial pass-rate band and
  separate it from saturated and failed tasks.
- [07 Difficulty calibration](07_difficulty_calibration/) — grow task difficulty
  until a strong model stops producing a wall of full bars.
- [08 Async rollouts](08_async_rollouts/) — use `arun_rollouts` and the async SFT
  exporter inside an existing event loop.
- [09 Task selection](09_task_selection/) — run a proven subset and rerun only
  tasks that need more evidence.

### Dataset export

- [10 Export sft](10_export_sft/) — select learnable tasks, keep passing attempts,
  and write portable conversational JSONL.
- [11 Export provenance](11_export_provenance/) — inspect the score and fingerprint
  sidecar that keeps training rows auditable.
- [12 Trainer loader](12_trainer_loader/) — validate and stream exported messages
  through a small trainer-facing loader without pretending training occurred.

### Comparing runs

- [13 Saved baselines](13_saved_baselines/) — save, reload, and protect plaintext
  rollout evidence for later comparison.
- [14 Environment diff](14_environment_diff/) — diff identical environments under
  different `gpt-6.1-terra` policy settings and handle fingerprint mismatches.
- [15 Prompt comparison](15_prompt_comparison/) — compare before/after prompt
  summaries when the environment fingerprint changes by design.
- [16 Policy settings](16_policy_settings/) — compare low and high reasoning effort
  while keeping the model family fixed.

### Reliability and evidence

- [17 Tool reliability](17_tool_reliability/) — measure tool grounding over a
  distribution and compare repeated `ReliabilityEval` verdicts with the scorer.
- [18 Execution matching](18_execution_matching/) — distinguish clean executions
  from requested, failed, or wrong-argument calls.
- [19 Error analysis](19_error_analysis/) — inspect unscored attempts, scorer
  errors, and public `StopReason` values without folding them into failures.
- [20 Report drilldown](20_report_drilldown/) — move from the grid to failed-only
  reports and a single attempt's full transcript.

### Task domains

- [21 Math](21_math/) — exact arithmetic ladders whose difficulty grows past
  single-operation saturation.
- [22 Sql generation](22_sql_generation/) — execute generated SQL against
  in-memory fixtures, including joins and window functions.
- [23 Code fixes](23_code_fixes/) — verify constrained bug fixes against explicit
  regression cases.
- [24 Structured extraction](24_structured_extraction/) — score typed extraction
  when dates, fields, and nested records conflict.
- [25 Support triage](25_support_triage/) — apply precedence rules to genuinely
  multi-intent support tickets.
- [26 Multi step tools](26_multi_step_tools/) — verify required tool chains,
  arguments, and execution order.

### From evidence to a gate

- [27 Verified dataset](27_verified_dataset/) — run, curate the middle band,
  export passing text attempts, and inspect the resulting manifest end to end.
- [28 Ci gating](28_ci_gating/) — turn `summary()` and per-task floors into a
  process exit decision suitable for CI.

## Read the results

- For Boolean scores, a task in the **learning zone** has both a pass and a
  failure. With numeric scores, values can vary while every attempt stays
  on the same side of the pass threshold. Inspect both scores and pass rates.
- The supervised fine-tuning exporter keeps eligible text conversations.
  It skips runs that use tools. Inspect skipped rows and the metadata file
  before using an export. Exporting a file does not train a model.
- Baselines and exports can contain prompts, replies and tool results.
  Use sample data and keep the files private. See [verification notes](TEST_LOG.md)
  for the checks run without live providers.
