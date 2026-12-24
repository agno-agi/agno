# LMStudio Cookbook

> Note: Fork and clone this repository if needed

### 1. [Install](https://lmstudio.ai/) LMStudio and download a model

Run your chat model using LMStudio. For the examples below make sure to get `qwen2.5-7b-instruct-1m`. Please also make sure that the status is set to `Running` and the model is reachable at `http://127.0.0.1:1234/v1`.

### 2. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 3. Install libraries

```shell
uv pip install -U agno openai ddgs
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

### 7. Run Agent that uses storage

The next three examples persist data in PostgreSQL. The storage example can also search the web.

```shell
uv pip install sqlalchemy 'psycopg[binary]' pgvector pypdf
./cookbook/scripts/run_pgvector.sh
```

```shell
python cookbook/90_models/lmstudio/db.py
```

### 8. Run Agent that uses knowledge

This example downloads a PDF and stores vectors in the `lmstudio_recipes` table. The default OpenAI embedder needs `OPENAI_API_KEY` and can incur charges.

```shell
python cookbook/90_models/lmstudio/knowledge.py
```

### 9. Run Agent that uses memory

```shell
python cookbook/90_models/lmstudio/memory.py
```

### 10. Run Agent that takes image as input

Load `llama3.2-vision` in LM Studio. This script downloads a photo from Wikimedia.

```shell
python cookbook/90_models/lmstudio/image_agent.py
```
