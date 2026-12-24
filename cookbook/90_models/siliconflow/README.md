# SiliconFlow

Set `SILICONFLOW_API_KEY` for the service region that issued the key. Each script requires a region so you choose where the prompt and credentials go. Use `--region global` for `https://api.siliconflow.com/v1` or `--region china` for `https://api.siliconflow.cn/v1`. The commands below use a [global account](https://cloud.siliconflow.com). Check that `openai/gpt-oss-120b` is available in your region for chat and JSON mode. For tools, set `SILICONFLOW_MODEL_ID` to a [function-calling model](https://docs.siliconflow.com/en/userguide/guides/function-calling) from the same region.

Activate a Python environment at the repository root. Hosted requests can incur charges. Install the client and any extra packages listed for your example.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/siliconflow/basic.py --region global
```

`basic.py` and `tool_use.py` stream one reply by default. Add `--async` to use the asynchronous client, `--no-stream` to wait for the full response, or both. Web search uses DDGS from your application and can require a second model call.

## Examples

| Command | Extra packages | What to try |
| --- | --- | --- |
| `python cookbook/90_models/siliconflow/basic.py --region global` | — | Explain quantum computing in two sentences. Change the target audience and compare the wording. |
| `python cookbook/90_models/siliconflow/tool_use.py --region global` | `ddgs` | Find the release date of Python 3.12.0. Verify it on the linked release page, then try a different version. |
| `python cookbook/90_models/siliconflow/structured_output.py --region global` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. The model uses JSON mode and Agno validates the fields locally. |
| `python cookbook/90_models/siliconflow/retry.py --region global MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
