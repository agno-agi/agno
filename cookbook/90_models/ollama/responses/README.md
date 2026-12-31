# Ollama Responses

Start Ollama 0.13.3 or later on `http://localhost:11434`. Run one example from the Agno repository root in an activated environment. The model download can require several gigabytes of disk space.

```sh
uv pip install agno ollama openai
unset OLLAMA_API_KEY
export OLLAMA_HOST="http://localhost:11434"
ollama pull gpt-oss:20b
python cookbook/90_models/ollama/responses/basic.py --stream
```

The [basic example](basic.py) uses `/v1/responses`. Look for a two-sentence mystery. Add `--async` for the async client, remove `--stream` for the complete reply, or combine the flags. Each request is independent. Compare the [native Chat example](../chat/basic.py) that uses `/api/chat`.

## Choose a server

- The default endpoint is local. The scripts explicitly omit the cloud API key for local runs.
- Pass `--host` to `basic.py` with a trusted server URL to use another Ollama instance without cloud credentials. Use only prompts you can share with that server.
- For a direct cloud request, set `OLLAMA_API_KEY` in a separate shell. Run `python cookbook/90_models/ollama/responses/basic.py --cloud` only if the hosted service supports this protocol and model for your account. Cloud calls can incur charges. Use one of `--host` and `--cloud` at a time.

## Try a schema or a search tool

[Structured output](structured_output.py) validates a movie pitch locally. Inspect the characters in the printed JSON. Change the setting and try again.

```sh
python cookbook/90_models/ollama/responses/structured_output.py
```

[Tool use](tool_use.py) requires function calling and sends search queries to DuckDuckGo. Verify the source links in the answer.

```sh
uv pip install ddgs
python cookbook/90_models/ollama/responses/tool_use.py --stream
```
