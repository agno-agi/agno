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
- [Retry](retry.py) uses an invalid model ID on purpose. Replace it with an installed model to get an answer.
- [Cloud](ollama_cloud.py) needs `OLLAMA_API_KEY` and sends the prompt to Ollama Cloud.

## Storage and search

[Chat history](db.py) can search the web. [Memory](memory.py) saves user facts and session summaries. [Knowledge](knowledge.py) downloads a recipe PDF and saves its embeddings in the `ollama_recipes` table. All three persist data in PostgreSQL.

```sh
uv pip install sqlalchemy 'psycopg[binary]' pgvector pypdf ddgs
./cookbook/scripts/run_pgvector.sh
python cookbook/90_models/ollama/chat/knowledge.py
```
