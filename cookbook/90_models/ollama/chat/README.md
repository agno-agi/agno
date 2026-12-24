# Ollama Chat

Start [Ollama](https://ollama.com/) and install the client in your active Python environment. Leave `OLLAMA_API_KEY` unset for local runs. When it is set, Agno can send requests to Ollama Cloud and incur charges.

```sh
uv pip install agno ollama
ollama pull llama3.2
python cookbook/90_models/ollama/chat/structured_output.py
```

The agent prints a movie script as JSON. Replace New York with another setting and compare the characters. Try [set_temperature.py](set_temperature.py) to vary how the model writes a short story.

## More examples

Pull the model named in each script before running it locally.

- [Image input](image_agent.py) uses `llama3.2-vision` with a local receipt. [Gemma](demo_gemma.py) tries the same prompt with `gemma3:12b`.
- [Qwen](demo_qwen.py) needs `yfinance` and contacts Yahoo Finance.
- [Retry](retry.py) takes an installed model ID. Run `python cookbook/90_models/ollama/chat/retry.py llama3.2`. Add `--no-retries` to disable Agno’s retries.
- [Cloud](ollama_cloud.py) needs `OLLAMA_API_KEY` and sends the prompt to Ollama Cloud.

## Storage and search

[Chat history](db.py) uses `llama3.1:8b` for two turns in one session. [Memory](memory.py) uses `qwen2.5:latest` to save a lunch preference for a new dinner session. Both scripts use temporary SQLite databases. [Knowledge](knowledge.py) uses `llama3.2` for chat and embeddings in a temporary LanceDB index. Change the simmer time in the recipe and check the answer.

```sh
uv pip install sqlalchemy lancedb
ollama pull llama3.1:8b
ollama pull qwen2.5:latest
python cookbook/90_models/ollama/chat/db.py
python cookbook/90_models/ollama/chat/memory.py
python cookbook/90_models/ollama/chat/knowledge.py
```
