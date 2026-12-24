# IBM WatsonX

[Models overview](https://dataplatform.cloud.ibm.com/docs/content/wsj/analyze-data/fm-models.html?context=wx)

Check which models are available in your region.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Configure watsonx.ai

```shell
export IBM_WATSONX_API_KEY=***
export IBM_WATSONX_PROJECT_ID=***
# Set IBM_WATSONX_URL if your service is outside eu-de.
```

### 3. Install libraries

```shell
uv pip install -U ibm-watsonx-ai ddgs agno
```

### 4. Run basic agent

```shell
python cookbook/90_models/ibm/watsonx/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/ibm/watsonx/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/ibm/watsonx/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/ibm/watsonx/db.py
```

### 8. Run Agent that uses knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/ibm/watsonx/knowledge.py
```

### 9. Read a receipt from JPEG bytes

Confirm your deployment has access to `mistralai/mistral-small-3-1-24b-instruct-2503`. The script sends the receipt to IBM and can incur charges. Compare the extracted prices with the printed total.

```shell
python cookbook/90_models/ibm/watsonx/image_agent_bytes.py
```
