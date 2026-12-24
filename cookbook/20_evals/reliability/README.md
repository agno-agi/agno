# Tool call reliability

Check the actual tool names and arguments captured during a run. Start with the single-call calculator. Try changing an expected argument and look at the failed checks. The judge examples cover the quality of the final answer separately.

Use the [demo environment](../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/reliability/single_tool_calls/calculator.py
```

- [Single calls](single_tool_calls/) check tool names and arguments.
- [Multiple calls](multiple_tool_calls/) compare exact and subset matching.
- [Team calls](team/) cover delegated web searches.

## Examples

- [db_logging.py](db_logging.py) · Save the outcome of a factorial tool check and read it from SQLite.
- [reliability_async.py](reliability_async.py) · Await both the agent response and the tool call evaluation.
