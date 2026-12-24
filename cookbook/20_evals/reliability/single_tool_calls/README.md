# Check a single tool call

Look for a factorial call followed by a separate multiplication check. Swap the expected operands to see how an argument check can fail even when the product is correct.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/reliability/single_tool_calls/calculator.py
```
