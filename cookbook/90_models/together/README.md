# Together

From the repository root, activate a virtual environment and set `TOGETHER_API_KEY`. Model and embedding requests may incur charges.

```shell
uv pip install -e libs/agno openai
```

Set `TOGETHER_MODEL_ID` to a chat model that supports your chosen mode and tool calls. For the image examples set `TOGETHER_VISION_MODEL_ID` to a vision model. For structured output set `TOGETHER_STRUCTURED_MODEL_ID` to a model that supports JSON mode.

`basic.py` and `tool_use.py` run synchronously by default. Add `--async`, `--stream`, or both to select one mode per run.

```shell
python cookbook/90_models/together/basic.py
python cookbook/90_models/together/basic.py --async --stream
```

## Examples

Run each command from the repository root. Install any extra packages in its row with `uv pip install`.

| Command | Extra packages | What to check |
| --- | --- | --- |
| `python cookbook/90_models/together/basic.py` | — | Write a two-sentence story about a clock that stops at noon. Change the time and compare the ending. |
| `python cookbook/90_models/together/tool_use.py` | `ddgs` | Use `ddgs` to find a recent rail story in France. Open the cited source to check the date. |
| `python cookbook/90_models/together/structured_output.py` | — | Generate a mystery set in New York and print the validated movie pitch. Check the characters and ending. |
| `python cookbook/90_models/together/image_agent.py` | — | Send the bundled receipt to the model. Compare the line items with the total. |
| `python cookbook/90_models/together/image_agent_bytes.py` | — | Read the same receipt as bytes and send it to the model. Check the total against the receipt. |
| `python cookbook/90_models/together/image_agent_with_memory.py` | — | Ask for the receipt total, then divide it among three diners. The second request includes conversation history. |
| `python cookbook/90_models/together/image_url.py` | — | Send the model a public bridge URL. Use `--follow-up` for a second request that includes chat history and may send the URL again. |
| `python cookbook/90_models/together/retry.py MODEL_ID` | — | Replace `MODEL_ID` with a model available to your account. Add `--no-retries` to turn off Agno retries. SDK retry settings can still apply. |
