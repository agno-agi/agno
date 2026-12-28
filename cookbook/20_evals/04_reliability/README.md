# Tool call reliability

Check the actual tool names and arguments captured during a run. Start with the single-call calculator. Change the expected `n` from 10 to 5 and look for a failed argument check. A correct answer alone cannot establish whether the tool ran. The judge examples cover the quality of the final answer separately.

Use the [demo environment](../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. Each example scores one response locally. The agent or team may need several model requests to execute tools and answer.

```bash
.venvs/demo/bin/python cookbook/20_evals/04_reliability/single_tool_calls/calculator.py
```

- [Single calls](single_tool_calls/) check tool names and arguments.
- [Multiple calls](multiple_tool_calls/) compare strict and permissive checks on one response.
- [Team calls](team/) check a delegated news search and a ticker lookup against local sample data.

## Examples

- [db_logging.py](db_logging.py) · Save a factorial check to `tmp/evals/reliability.db` and retrieve its verdict by run ID.
- [reliability_async.py](reliability_async.py) · Await both the agent response and the tool call evaluation.
