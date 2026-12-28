# OpenAI Decisions Cookbook

OpenAI's Decisions API answers typed questions with probabilities instead of generating text.

### 1. Export your `OPENAI_API_KEY`

```shell
export OPENAI_API_KEY=***
```

### 2. Install libraries

The Decisions API needs `openai>=3.26.0`.

```shell
uv pip install -U "agno[openai-decisions]"
```

### 3. Ask typed questions

```shell
python cookbook/90_models/openai/decisions/basic.py
```

### 4. Fill a pydantic schema

```shell
python cookbook/90_models/openai/decisions/schema.py
```
