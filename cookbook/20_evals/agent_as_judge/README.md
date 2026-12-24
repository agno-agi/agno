# Agent as judge

Start with the batch of three sample replies. Check the number of grades returned before reading the pass rate. Try a stricter criterion. A judge sees the input and final answer. Use [reliability checks](../reliability/) to inspect tool use.

Use the [demo environment](../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/agent_as_judge/agent_as_judge_batch.py
```

## Examples

- [agent_as_judge_basic.py](agent_as_judge_basic.py) · Compare two scoring thresholds and inspect sync and async SQLite records.
- [agent_as_judge_batch.py](agent_as_judge_batch.py) · Grade three customer service replies together and inspect the batch pass rate.
- [agent_as_judge_binary.py](agent_as_judge_binary.py) · Ask a judge for a yes-or-no decision about a reply’s tone.
- [agent_as_judge_custom_evaluator.py](agent_as_judge_custom_evaluator.py) · Use a strict evaluator to score a technical explanation out of ten.
- [agent_as_judge_eval_metrics.py](agent_as_judge_eval_metrics.py) · Compare the answering agent’s tokens with its evaluation hook’s tokens.
- [agent_as_judge_post_hook.py](agent_as_judge_post_hook.py) · Read the scores saved by synchronous and asynchronous evaluation hooks.
- [agent_as_judge_team.py](agent_as_judge_team.py) · Judge a team’s summary and inspect the saved evaluation.
- [agent_as_judge_team_post_hook.py](agent_as_judge_team_post_hook.py) · Evaluate a team response automatically after the team finishes.
- [agent_as_judge_with_guidelines.py](agent_as_judge_with_guidelines.py) · Grade a product answer using explicit requirements for units and variants.
- [agent_as_judge_with_tools.py](agent_as_judge_with_tools.py) · Score the explanation of a calculation, including the intermediate steps.
