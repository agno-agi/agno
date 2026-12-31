# Execution Matching

Match required behavior against tool executions rather than assistant-side
requests. Clean execution means the tool ran without an error or paused state;
argument matching reads the parsed arguments recorded on that execution.

## Files

- `match_execution.py` — combine a required validation tool with an exact computed argument.
- `failed_calls.py` — show that an attempted tool call which raises does not
  satisfy the scorer.
- `argument_matching.py` — use subset matching for an exact validation code
  while allowing extra actual arguments.

## When to use

Use this after [`17_tool_reliability/`](../17_tool_reliability/) when a model
can request the right tool but still execute the wrong operation. Continue to
[`19_error_analysis/`](../19_error_analysis/) to inspect failures in detail.

These tool-bearing runs are reliability evidence. The text-only SFT exporter
excludes them rather than dropping the tool trace and teaching an ungrounded
answer.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every example uses `gpt-6.1-terra` through
`OpenAIResponses`.

```bash
python cookbook/22_environments/18_execution_matching/match_execution.py
python cookbook/22_environments/18_execution_matching/failed_calls.py
python cookbook/22_environments/18_execution_matching/argument_matching.py
```
