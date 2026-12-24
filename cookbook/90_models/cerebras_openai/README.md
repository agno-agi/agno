# Cerebras with the OpenAI client

Set `CEREBRAS_API_KEY` for the model. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno cerebras-cloud-sdk openai lancedb sqlalchemy
```

## Chat history

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
python cookbook/90_models/cerebras_openai/db.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
python cookbook/90_models/cerebras_openai/knowledge.py
```

## Search with GPT-OSS

Use the OpenAI-compatible Cerebras endpoint to find two recent headlines from France. The search tool sends queries to a web search service. Compare the dates with the linked sources, then try another country.

```shell
uv pip install ddgs
python cookbook/90_models/cerebras_openai/oss_gpt.py
```
