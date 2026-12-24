# IBM WatsonX

[Models overview](https://dataplatform.cloud.ibm.com/docs/content/wsj/analyze-data/fm-models.html?context=wx)

Some of the supported models:

- `ibm/granite-20b-code-instruct`
- `ibm/granite-3-2b-instruct`
- `ibm/granite-3-8b-instruct`
- `meta-llama/llama-3-1-70b-instruct`
- `meta-llama/llama-3-1-8b-instruct`
- `meta-llama/llama-3-2-11b-vision-instruct`
- `meta-llama/llama-3-3-70b-instruct`
- `mistralai/mistral-large`
- `mistralai/mistral-small-24b-instruct-2501`
- `mistralai/mixtral-8x7b-instruct-v01`
- `mistralai/pixtral-12b`

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your AWS Credentials

```shell
export IBM_WATSONX_API_KEY=***
export IBM_WATSONX_PROJECT_ID=***
export IBM_WATSONX_URL=*** (optional, defaults to https://eu-de.ml.cloud.ibm.com)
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

### 9. Run Agent that uses images

```shell
python cookbook/90_models/ibm/watsonx/image_agent_bytes.py
```
