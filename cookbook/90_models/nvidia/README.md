# NVIDIA

Set `NVIDIA_API_KEY` for a hosted model. These examples select [Mistral Nemotron](https://build.nvidia.com/mistralai/mistral-nemotron) for chat and tool calls. Check availability in your account or choose another ID from the [model catalog](https://build.nvidia.com/models).

Activate a Python environment at the repository root. Hosted requests can incur charges. Install the client and any extra packages listed for your example.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/nvidia/basic.py
```

`basic.py` and `tool_use.py` stream one reply by default. Add `--async` to use the asynchronous client, `--no-stream` to wait for the full response, or both. Web search uses DDGS from your application and can require a second model call.

## Examples

| Command | Extra packages | What to try |
| --- | --- | --- |
| `python cookbook/90_models/nvidia/basic.py` | — | Write a two-sentence story about a clock that stops at noon. Change the time and compare the ending. |
| `python cookbook/90_models/nvidia/tool_use.py` | `ddgs` | Look for a recent rail story in France and open the cited source to verify the date. |
| `python cookbook/90_models/nvidia/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
