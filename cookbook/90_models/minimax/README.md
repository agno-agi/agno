# MiniMax

Create a key in the [MiniMax dashboard](https://platform.minimax.io/) and set `MINIMAX_API_KEY` for the international `https://api.minimax.io/v1` endpoint. Check the [model catalog](https://platform.minimax.io/docs/guides/models-intro) for `MiniMax-M3` access. Hosted requests can incur charges.

## Write a short story

Activate your Python environment at the repository root.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/minimax/basic.py
```

The default streams a single story. Use `--async` for the asynchronous client, `--no-stream` for a complete reply, or both. Change the setting and compare the ending.

## Search for a rail story

Look up a recent rail story in France. Check its date against the cited source. The local DDGS tool sends a web query and returns up to three results to the model. This can require a second model call. The example turns off thinking because the adapter does not replay every thinking block when it sends back tool results. See [MiniMax tool history and thinking controls](https://platform.minimax.io/docs/api-reference/text-openai-api).

```bash
uv pip install ddgs
python cookbook/90_models/minimax/tool_use.py
```

## Validate a movie pitch

Ask M3 for a JSON movie pitch and validate the returned text locally. Inspect the setting and ending. The default sends the schema as instructions. On endpoints that accept JSON object mode, add `--json-mode` to set `output_schema` and `use_json_mode=True`. Pydantic validates the fields locally in both modes.

```bash
python cookbook/90_models/minimax/structured_output.py
python cookbook/90_models/minimax/structured_output.py --json-mode
```
