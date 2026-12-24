# LMStudio Cookbook

> Note: Fork and clone this repository if needed

### 1. [Install](https://lmstudio.ai/) LMStudio and download a model

Run your chat model using LMStudio. For the text examples make sure to get `qwen2.5-7b-instruct-1m`. Please also make sure that the status is set to `Running` and the model is reachable at `http://127.0.0.1:1234/v1`.

### 2. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 3. Install libraries

```shell
uv pip install -U agno openai ddgs httpx
```

### 4. Run basic Agent

```shell
python cookbook/90_models/lmstudio/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/lmstudio/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/lmstudio/structured_output.py
```

### 7. Answer a follow-up from chat history

Change the workshop room and check the answer to the second prompt. The example keeps both turns in a temporary SQLite database.

```shell
uv pip install sqlalchemy
python cookbook/90_models/lmstudio/db.py
```

### 8. Search a recipe

Use a model that supports tool calls. The chat model runs locally. Set `OPENAI_API_KEY` for OpenAI embeddings. The embedder sends the recipe and the question to OpenAI and can incur charges. The script removes its LanceDB index on exit. Change the simmer time and check the answer.

```shell
uv pip install lancedb
python cookbook/90_models/lmstudio/knowledge.py
```

### 9. Recall preferences in a new session

Use a model that supports tool calls. Look for a saved lunch preference before the dinner suggestion. The temporary SQLite database lasts for this run.

```shell
uv pip install sqlalchemy
python cookbook/90_models/lmstudio/memory.py
```

### 10. Run Agent that takes image as input

Load `llama3.2-vision` in LM Studio. This script downloads a photo from Wikimedia and sends the JPEG to the local server. Compare the description with the original photo.

```shell
python cookbook/90_models/lmstudio/image_agent.py
```
