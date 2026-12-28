# Claude

Install `anthropic` and set `ANTHROPIC_API_KEY`. The comparison runs three model calls in total. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/anthropic/basic_reasoning.py
```

Look for 9.9 in both answers. The second adds a separate pass with extended thinking. Compare the event loops in the sync and async versions.

## Examples

- [async_reasoning_stream.py](async_reasoning_stream.py) — Stream async events from Claude and check for reasoning content.
- [basic_reasoning.py](basic_reasoning.py) — Compare one Claude call with an extra pass using extended thinking.
- [basic_reasoning_stream.py](basic_reasoning_stream.py) — Stream events from Claude and check for reasoning content.
