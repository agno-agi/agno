# Azure OpenAI

Run from the repository root with an activated Python environment. Set `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_ENDPOINT` for your Azure OpenAI resource. Use its root URL, such as `https://<your-resource>.openai.azure.com`. Set `AZURE_OPENAI_DEPLOYMENT` to the actual name of a Chat Completions deployment. Model, embedding and external search requests can incur charges.

```bash
uv pip install agno openai
python cookbook/90_models/azure/openai/basic.py --stream
```

Look for a two-sentence mystery. Remove `--stream` to wait for the full reply, or add `--async` to use the async client.

## Search the news

Choose a deployment that supports tool calls. The agent asks DDGS for up to five results from the past week. The search query goes to external providers. Check the source links and dates, then try another country.

```bash
uv pip install ddgs
python cookbook/90_models/azure/openai/tool_use.py
```

## Structure a reply

Use a deployment that supports structured output. [structured_output.py](structured_output.py) asks for a movie script and validates the reply against a Pydantic schema. Look for the title and characters in the printed JSON.

```bash
python cookbook/90_models/azure/openai/structured_output.py
```

## Carry a detail into the next turn

Both calls share a temporary SQLite database. Change the workshop room in the first prompt and check the answer to the second.

```bash
uv pip install sqlalchemy
python cookbook/90_models/azure/openai/db.py
```

## Retrieve a recipe

Set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for a separate deployment of `text-embedding-3-small`. Azure OpenAI embeds the recipe and question. Check the simmer time retrieved from the temporary LanceDB index.

```bash
uv pip install lancedb
python cookbook/90_models/azure/openai/knowledge.py
```

## Use the Responses API

[responses.py](responses.py) uses `AzureOpenAIResponses` and reads its own deployment setting. Set `AZURE_DEPLOYMENT` for a compatible deployment. Set `OPENAI_API_VERSION` if you need to override the default of `2025-04-01-preview`. Try asking for a Python example by changing the prompt after reading the explanation of regression testing.

```bash
python cookbook/90_models/azure/openai/responses.py
```
