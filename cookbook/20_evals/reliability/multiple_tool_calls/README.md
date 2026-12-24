# Compare exact and subset matching

Score one response twice. The first evaluation expects both multiplication and exponentiation. The second requires only multiplication and allows extra calls. Remove exponentiation from the first expectation and compare the verdicts.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/reliability/multiple_tool_calls/calculator.py
```
