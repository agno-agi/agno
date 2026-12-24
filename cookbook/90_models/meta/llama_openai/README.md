# Llama with the OpenAI client

Set `LLAMA_API_KEY` for the model. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno llama-api-client openai lancedb sqlalchemy
```

## Chat history

Use a temporary SQLite database to keep a workshop conversation together. Check for the Cedar room at 10 am and two saved turns. This temporary database lasts for one run.

```shell
python cookbook/90_models/meta/llama_openai/storage.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
python cookbook/90_models/meta/llama_openai/knowledge.py
```

## Memory across sessions

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
python cookbook/90_models/meta/llama_openai/memory.py
```

## Inspect tool call metrics

Model requests can incur charges. A local tool returns 14 available seats. Compare the token counts for the tool request and the answer with the run total. The streaming example also reports the session total. Check for eight seats left, then change the booking size and rerun.

```shell
python cookbook/90_models/meta/llama_openai/metrics.py
```
