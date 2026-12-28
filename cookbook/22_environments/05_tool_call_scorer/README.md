# Tool-call Scorer

Verify that an agent actually executed the tool a task depends on. A fluent
answer is not enough: `ToolCallScorer` reads successful executions from the run
record and scores the evidence.

## Files

- `verify_tools.py` — require one named tool execution.
- `with_arguments.py` — require both the tool name and an exact argument subset.
- `strict_tools.py` — reject clean executions of unexpected tool names with
  `allow_additional=False`.

## When to use

Use this scorer when reliability depends on grounding, lookup, or action rather
than answer text alone. Start with name matching, add argument checks when the
called resource matters, and use strict mode when unexpected tool types are unsafe
or expensive. Strict mode uses tool-name set semantics; it does not enforce exact
call cardinality for an expected tool.

This follows [`04_judge_scorer/`](../04_judge_scorer/) and its rubric-based
checks. Next, [`06_learning_zone/`](../06_learning_zone/) turns mixed outcomes
into a task-selection signal.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every example uses `gpt-6.1-terra` through
`OpenAIResponses`.

```bash
python cookbook/22_environments/05_tool_call_scorer/verify_tools.py
python cookbook/22_environments/05_tool_call_scorer/with_arguments.py
python cookbook/22_environments/05_tool_call_scorer/strict_tools.py
```
