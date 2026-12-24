# Azure OpenAI Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export environment variables

Use your Azure resource endpoint and the name of your chat deployment for the tool, history and knowledge examples. The chat adapter reads `AZURE_OPENAI_DEPLOYMENT`. The Responses API example below uses its own deployment setting. Calls to Azure can incur charges.

```shell
export AZURE_OPENAI_API_KEY=***
export AZURE_OPENAI_ENDPOINT="https://<your-resource-name>.openai.azure.com"
export AZURE_OPENAI_DEPLOYMENT="your-chat-deployment-name"
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/azure/openai/basic.py
```

### 5. Run Agent with Tools

Use a deployment that supports tool calls. The agent asks DDGS for up to five news results from the past week, then summarizes two reports. Your query goes to a search provider as well as Azure. Check the dates and source links, then change the country.

```shell
python cookbook/90_models/azure/openai/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/azure/openai/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/azure/openai/db.py
```

### 8. Run Agent that uses knowledge

Set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for an Azure OpenAI deployment of `text-embedding-3-small`. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/azure/openai/knowledge.py
```

### 9. Run Agent using the Responses API

The Responses API example uses `AzureOpenAIResponses`. Set the resource endpoint and use your own deployment name. This paid request should explain a regression test. Try asking for a Python example.

```shell
export AZURE_OPENAI_API_KEY=***
export AZURE_OPENAI_ENDPOINT="https://<your-resource-name>.openai.azure.com"  # resource root, no path
export AZURE_DEPLOYMENT="your-deployment-name"
export OPENAI_API_VERSION="2025-04-01-preview"  # Optional, this is the default
```

```shell
python cookbook/90_models/azure/openai/responses.py
```
