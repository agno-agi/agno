# Azure AI Foundry (classic)

These examples use the legacy `azure-ai-inference` SDK. Use an existing compatible deployment and verify that it supports the requested inputs. The image examples send a sample receipt to Azure and can incur charges.

Install `azure-ai-inference` and `aiohttp`. Set `AZURE_API_KEY` and point `AZURE_ENDPOINT` at the Llama 4 Scout deployment. Compare the total for [a path](image_agent.py) and [raw bytes](image_agent_bytes.py).

```shell
python cookbook/90_models/azure/ai_foundry/image_agent.py
```

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export environment variables

Use an existing classic chat deployment that supports streaming. Set `AZURE_FOUNDRY_DEPLOYMENT` to the deployment name for history and knowledge examples. Requests can incur charges.

```shell
export AZURE_API_KEY=***
export AZURE_FOUNDRY_DEPLOYMENT="your-chat-deployment-name"
export AZURE_ENDPOINT="https://<your-host-name>.services.ai.azure.com/models"
export AZURE_API_VERSION="2024-05-01-preview"
```

You can get the endpoint from the [Azure AI Foundry portal](https://ai.azure.com/). Click on the deployed model and copy the "Target URI"

### 3. Install libraries

```shell
uv pip install -U azure-ai-inference aiohttp openai ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/azure/ai_foundry/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/azure/ai_foundry/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/azure/ai_foundry/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/azure/ai_foundry/db.py
```

### 8. Run Agent that uses knowledge

Set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for an Azure OpenAI deployment of `text-embedding-3-small`. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/azure/ai_foundry/knowledge.py
```
