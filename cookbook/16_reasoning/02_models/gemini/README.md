# Gemini

Install `google-genai` and set `GOOGLE_API_KEY`. The comparison makes three model calls. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/gemini/basic_reasoning.py
```

Both answers should identify 9.9 as larger. The second uses an extra high-thinking stage before the low-thinking answer. Change the thinking level and inspect the returned character count. This comparison also changes the number of calls.

## Examples

- [async_reasoning_stream.py](async_reasoning_stream.py) — Stream async events from Gemini and check for reasoning content.
- [basic_reasoning.py](basic_reasoning.py) — Compare a single Gemini call with a separate high-thinking pass.
- [basic_reasoning_stream.py](basic_reasoning_stream.py) — Stream events from Gemini and check for reasoning content.
