# IBM watsonx.ai

Follow the [watsonx.ai setup](watsonx/) to set your project ID, API key and regional endpoint. Run one command at a time from the repository root in an active Python environment. Hosted requests can incur charges.

```bash
uv pip install agno ibm-watsonx-ai six
python cookbook/90_models/ibm/watsonx/basic.py --stream
```

Look for a two-sentence mystery set in a greenhouse. Try `--async` or use `--model` with another model available in your region.

To compare [retry settings](../README.md#compare-retry-settings), pass the model ID to [retry.py](retry.py). Look for a short workshop title. Add `--no-retries` to disable Agno’s retries.
