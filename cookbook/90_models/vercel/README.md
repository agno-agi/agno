# Vercel Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### Obtain a V0 API key

- Go to [V0](https://v0.app)
- Go to settings and obtain an API key

### 2. Export your `V0_API_KEY`

```shell
export V0_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/vercel/basic.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/vercel/knowledge.py
```
