# Azure OpenAI Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export environment variables

Navigate to the AzureOpenAI on the [Azure Portal](https://portal.azure.com/) and create a service. Then, using the Azure AI Foundry portal, create a deployment and set your environment variables.

```shell
export AZURE_OPENAI_API_KEY=***
export AZURE_OPENAI_ENDPOINT="https://<your-resource-name>.openai.azure.com/openai/deployments/<your-deployment-name>"
export AZURE_API_VERSION="2024-10-21"  # Optional
export AZURE_DEPLOYMENT=***  # Optional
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

- DuckDuckGo Search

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
