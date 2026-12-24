# DeepInfra

Run these commands from the Agno repository root in an active virtual environment. Set `DEEPINFRA_API_KEY` for your account. Check the [model catalog](https://deepinfra.com/models) for access and pricing. Requests can incur charges.

## Read one response

[Basic](basic.py) uses `microsoft/phi-4`. Look for a two-sentence library mystery. Change the setting and try again.

```sh
uv pip install -U agno openai
python cookbook/90_models/deepinfra/basic.py --stream
```

Remove `--stream` to wait for the complete answer. Add `--async` to either mode to use the async client. To handle text chunks yourself, run the synchronous event loop instead.

```sh
python cookbook/90_models/deepinfra/basic.py --events
```

## Search the web

The [search example](tool_use.py) uses `deepseek-ai/DeepSeek-V4-Flash-0731` and sends queries to public search services. Verify access to a [tool-capable model](https://docs.deepinfra.com/chat/tool-calling). The tool result can trigger a second model request.

```sh
uv pip install ddgs
python cookbook/90_models/deepinfra/tool_use.py
```

Compare the Python release date with its announcement. This example streams by default. Use `--no-stream` to wait for the complete answer or `--async` to run asynchronously. Combine both to await a complete answer.

## Validate a movie pitch

[JSON mode](json_output.py) asks for a JSON object. Pydantic checks the result against `MovieScript`. Look for a list of characters and a short plot. Change the setting and try again.

```sh
python cookbook/90_models/deepinfra/json_output.py
```

[Retry](retry.py) takes a model ID, for example `python cookbook/90_models/deepinfra/retry.py microsoft/phi-4`. Model errors can trigger up to three additional attempts. The script disables SDK retries. Add `--no-retries` to turn off Agno retries.
