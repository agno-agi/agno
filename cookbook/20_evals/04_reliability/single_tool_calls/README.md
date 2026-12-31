# Check a single tool call

One request asks for 10 factorial. Compare the answer with 3,628,800 and look for `factorial` under both passed tool calls and passed argument checks.

To isolate an argument mismatch, change `n` to 5 in the expectation and keep the prompt unchanged. A call with `n=10` will still match the tool name and fail the argument check.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls.

```bash
.venvs/demo/bin/python cookbook/20_evals/04_reliability/single_tool_calls/calculator.py
```
