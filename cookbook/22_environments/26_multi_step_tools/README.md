# Multi-step Tools

Verify workflows that need several read-only tool executions rather than one
lookup. The examples progress from required tool names to exact arguments and
finally an ordered dependency chain.

## Files

- `verify_chain.py` — require both plan and hub-window lookups.
- `exact_arguments.py` — verify the exact record arguments used at both steps.
- `call_sequence.py` — score dependency order and the checksum-selected records
  together with a `CodeScorer`.

## When to use

Use multi-step verification when a plausible final answer can hide a skipped,
misrouted, or prematurely executed lookup. Name checks answer whether every
step ran; argument checks answer whether it ran against the right records; a
sequence check protects dependencies between steps.

This follows the domain tasks in
[`25_support_triage/`](../25_support_triage/). Tool-bearing attempts are not
portable text-only SFT examples, so the verified dataset in
[`27_verified_dataset/`](../27_verified_dataset/) uses tool-free tasks.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
All tools are read-only. Score executions, not a
model's claim that it used a tool.

```bash
python cookbook/22_environments/26_multi_step_tools/verify_chain.py
python cookbook/22_environments/26_multi_step_tools/exact_arguments.py
python cookbook/22_environments/26_multi_step_tools/call_sequence.py
```
