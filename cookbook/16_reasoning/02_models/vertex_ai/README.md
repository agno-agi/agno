# Vertex AI

Install `google-genai`. Enable the Vertex AI API in a billed Google Cloud project, configure Application Default Credentials with permission to call Vertex AI, and set `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`. Choose a location offering Gemini 3.7 Flash or adjust the model and its thinking settings. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/vertex_ai/basic_reasoning_stream.py
```

Expect 925 and a count of reasoning characters returned. Try a lower thinking level. Thought summaries may be empty.

## Examples

- [basic_reasoning_stream.py](basic_reasoning_stream.py) — Stream async events from Gemini on Vertex AI and check for reasoning content.
