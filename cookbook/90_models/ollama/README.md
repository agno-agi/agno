# Ollama

Choose a protocol and run one example from the Agno repository root. Start [Ollama](https://ollama.com/) on `http://localhost:11434` for local use. Pulling a model downloads weights and can require several gigabytes of disk space.

## Native chat

From an activated Python environment, ask Llama for a two-sentence mystery.

```sh
uv pip install agno ollama
unset OLLAMA_API_KEY
export OLLAMA_HOST="http://localhost:11434"
ollama pull llama3.1:8b
python cookbook/90_models/ollama/chat/basic.py --stream
```

[Chat examples](chat/README.md) use `/api/chat`. Try a tool, a vision model or a two-turn conversation. History and memory use temporary SQLite databases. Recipe retrieval uses local embeddings and a temporary LanceDB index.

## Responses

[Responses examples](responses/README.md) use `/v1/responses` through Ollama’s OpenAI-compatible API. Start Ollama 0.13.3 or later and check that you have enough memory to run `gpt-oss:20b`.

```sh
uv pip install agno ollama openai
unset OLLAMA_API_KEY
export OLLAMA_HOST="http://localhost:11434"
ollama pull gpt-oss:20b
python cookbook/90_models/ollama/responses/basic.py --stream
```

In both basic examples, remove `--stream` to print the completed answer or add `--async` to use the asynchronous client.

## What can leave your machine

[Ollama Cloud](chat/README.md#use-ollama-cloud) receives prompts and can incur charges. Use a separate shell with the cloud key. For local inference, use installed local weights. A cloud-backed model on a signed-in server can still send data to a hosted service.

The [chat search](chat/tool_use.py) and [Responses search](responses/tool_use.py) examples send queries to external search services. The [Qwen example](chat/demo_qwen.py) requests a quote from Yahoo Finance.
