# Inspect a rollout, then run your own

An attempt is one independent run of the agent on a task. The grid groups
attempts by task so you can see which answers vary.

## Read four saved attempts

From the repository root with `agno` installed, run
[inspect_rollouts.py](inspect_rollouts.py). No model or API key is needed.

```bash
python cookbook/22_environments/00_quickstart/inspect_rollouts.py
```

Look for a pass rate of `0.75`. Only `cartons` has both a pass and a failure.
Open the [sample](../data/sample_rollouts.json) and compare the two answers
for packing 25 bottles into cartons of six.

## Run a live example

The remaining seven scripts use OpenAI and incur charges. Install `openai`
and set `OPENAI_API_KEY`. Run one example at a time. An attempt can require
several requests, especially with tools or a judge.

```bash
python cookbook/22_environments/00_quickstart/first_environment.py
```

The first task asks for `17 × 23`. Check the score for `391`, then compare
the eight attempts on the longer calculation. Change `k` to control how many
times the agent sees each task.

| Example | Attempts | What to look for |
| --- | ---: | --- |
| [First environment](first_environment.py) | 16 | Compare the grid with the machine-readable summary. |
| [Export conversations](export_sft.py) | 24 | Keep passing text answers from tasks with mixed results. |
| [Tool reliability](tool_reliability.py) | 24 | Count completed order lookups, even when the customer suggests an answer. |
| [Judge a reply](judge_rubric.py) | 12 | Inspect the reasons for scores below 9. Each reply also needs a judge request. |
| [Compare models](compare_models.py) | 80 | Compare two models on the same [five tickets](data/support_triage.jsonl) with eight attempts per ticket per model. |
| [Inspect an attempt](inspect_attempt.py) | 24 | Read the transcript for a claim about an order. |
| [Support triage](support_triage.py) | 48 | Check which ambiguous tickets have both correct and incorrect labels. |

The export and comparison examples can replace files in `data/generated/`
next to these scripts. Baselines contain plaintext answers and prompts.
If no task has mixed results, the export examples leave existing files alone.

## Preview the batch

The [batch list](../../scripts/batch.txt) includes the local inspection and
the first live example. Preview both without making a model request.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/22_environments/00_quickstart --dry-run --include-models
```

Next, [inspect fingerprints and summaries](../01_first_environment/),
[find mixed results](../06_learning_zone/) or [export saved examples](../10_export_sft/).
