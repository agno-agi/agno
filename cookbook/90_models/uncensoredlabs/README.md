# UncensoredLabs Cookbook

This cookbook demonstrates how to use [UncensoredLabs](https://uncensoredlabs.dev) with the Agno framework. UncensoredLabs provides a privacy-first OpenAI-compatible inference API (`https://uncensoredlabs.dev/v1`) for standard and abliterated open-weight frontier models with 1,048,576-token context windows and zero prompt/response retention.

> **Prerequisites**: Fork and clone this repository if needed

## Quick Start

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `UNCENSOREDLABS_API_KEY`

Create an API key in the [UncensoredLabs dashboard](https://uncensoredlabs.dev/dashboard/keys) (new accounts include a $0.10 trial credit, no card required).

```shell
export UNCENSOREDLABS_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/uncensoredlabs/basic.py
```

### 5. Run Agent with Tools

```shell
python cookbook/90_models/uncensoredlabs/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/uncensoredlabs/structured_output.py
```

## Model IDs

The live public catalog at `GET https://uncensoredlabs.dev/v1/models` (and https://uncensoredlabs.dev/models) lists all available models, context windows (1,048,576 tokens), capabilities, and pricing, including `deepseek-v4.1-flash-fast`, `deepseek-v4.1-flash-1017-abliterated`, `deepseek-v4.1-flash-abliterated-fast`, `minimax-m3.1-flash`, `kimi-k3.1-pro`, `kimi-k3.1-pro-abliterated`, `glm-5.3-abliterated`, and `glm-5.3-flash-abliterated`.

## Resources & Support

- [Website](https://uncensoredlabs.dev)
- [Model Catalog](https://uncensoredlabs.dev/models)
- [Documentation](https://uncensoredlabs.dev/docs)
- [API Keys](https://uncensoredlabs.dev/dashboard/keys)
