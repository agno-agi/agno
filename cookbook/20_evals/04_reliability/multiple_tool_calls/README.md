# Compare strict and permissive tool checks

Score one response twice. The first evaluation expects both multiplication and exponentiation. The second requires only multiplication and allows extra calls. If the agent only multiplies, the first check fails and the second passes. If it uses both tools, look for `exponentiate` under additional calls in the second result.

The checks match tool names. They do not check the order, repetition count or arithmetic. Compare the printed answer with 2,500.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls.

```bash
.venvs/demo/bin/python cookbook/20_evals/04_reliability/multiple_tool_calls/calculator.py
```
