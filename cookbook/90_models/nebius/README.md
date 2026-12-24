# Nebius

Set `NEBIUS_API_KEY` for authentication and `NEBIUS_MODEL_ID` to an available chat model in your Nebius account. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno openai lancedb sqlalchemy
```

## Chat history

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
python cookbook/90_models/nebius/db.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
python cookbook/90_models/nebius/knowledge.py
```
