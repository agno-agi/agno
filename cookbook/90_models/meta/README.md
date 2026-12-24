# Meta Llama API

From the repository root, activate a virtual environment and set `LLAMA_API_KEY`. Model and embedding requests may incur charges.

```shell
uv pip install -e libs/agno llama-api-client openai
```

Choose a model available to your account. The [native Llama examples](llama/README.md) use Meta’s SDK. The [OpenAI-compatible examples](llama_openai/README.md) and the retry example below use `LlamaOpenAI`. Install both packages for the compatible client.

## Examples

Run each command from the repository root. Install any extra packages in its row with `uv pip install`.

| Command | Extra packages | What to check |
| --- | --- | --- |
| `python cookbook/90_models/meta/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
