# Llama

Set `LLAMA_API_KEY` for the model. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno llama-api-client openai lancedb sqlalchemy
```

## Chat history

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
python cookbook/90_models/meta/llama/db.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
python cookbook/90_models/meta/llama/knowledge.py
```

The async version awaits both indexing and the response. It uses the same API keys and a separate temporary index. Check for an 11-minute simmer and lime zest after the heat is off.

```shell
python cookbook/90_models/meta/llama/async_knowledge.py
```

## Memory across sessions

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
python cookbook/90_models/meta/llama/memory.py
```

## Inspect tool call metrics

Model requests can incur charges. A local tool returns 14 available seats. Compare the token counts for the tool request and the answer with the run total. Check for eight seats left, then change the booking size and rerun.

```shell
python cookbook/90_models/meta/llama/metrics.py
```
