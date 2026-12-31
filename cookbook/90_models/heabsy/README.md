# Heabsy Cookbook

This cookbook demonstrates how to use Heabsy with the Agno framework. Heabsy is an
OpenAI-compatible inference API for open models (`https://api.heabsy.com/v1`).

> **Prerequisites**: Fork and clone this repository if needed

## Quick Start

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `HEABSY_API_KEY`

Get an API key in the Heabsy console (https://platform.heabsy.com); accounts are opened on
request at https://heabsy.com/contacts.

```shell
export HEABSY_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs agno
```

### 4. Ask a question

Both examples run one prompt. Add `--stream`, `--async` or both to change modes. Check model access and pricing before running.

```shell
python cookbook/90_models/heabsy/basic.py
```

### 5. Search for recent research

Check the dates and cited sources. Web search can send queries to external providers and trigger additional model requests.

```shell
python cookbook/90_models/heabsy/tool_use.py
```

### 6. Validate a movie pitch

[structured_output.py](structured_output.py) asks Qwen for a mystery set in New York. Look for the six fields in the printed JSON, including the list of character names. Change the missing object in the prompt and compare the endings.

```shell
python cookbook/90_models/heabsy/structured_output.py
```

## Model Ids

The examples use `qwen38` (Qwen3.8 27B): up to 32,768 output tokens, vision input, tool calling
and structured output. The endpoint lists the current models at `GET /v1/models`, and the
catalog, including context sizes, is at https://heabsy.com/models.

Reasoning is on or off per request through `chat_template_kwargs.enable_thinking`, for example:

```python
Heabsy(id="qwen38", extra_body={"chat_template_kwargs": {"enable_thinking": False}})
```

Models in the EEA tier run on dedicated GPUs in EEA data centres with zero data retention;
models routed through third parties are labelled as such in the catalog.

Heabsy has no `/v1/embeddings` endpoint, so use a different embedder for knowledge bases.

## Resources & Support

### Official Links
- [Website](https://heabsy.com)
- [Platform](https://heabsy.com/platform)
- [Model Catalog](https://heabsy.com/models)
- [API Reference](https://api.heabsy.com/docs)
- [Console](https://platform.heabsy.com)

### API Reference
- **Base URL**: `https://api.heabsy.com/v1`
- **Models Endpoint**: `https://api.heabsy.com/v1/models`
