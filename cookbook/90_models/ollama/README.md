# Ollama Cookbook

> Note: Fork and clone this repository if needed

## Setup

### 1. Install Ollama

[Install Ollama](https://github.com/ollama/ollama?tab=readme-ov-file#macos) and pull a model:

```shell
ollama pull llama3.1:8b
```

### 2. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 3. Install libraries

```shell
pip install -U ollama agno openai ddgs
```

Leave `OLLAMA_API_KEY` unset for local use. Setting it can send requests to Ollama Cloud and incur charges. See the [Chat](chat/README.md) and [Responses](responses/README.md) guides for model and package requirements.

---

## Chat API Examples

The `chat/` folder contains examples using the native Ollama Chat API.

### Basic Usage

```shell
python cookbook/90_models/ollama/chat/basic.py
```

### Tools and Structured Output

The tool example can search the web.

```shell
ollama pull llama3.2
# Tool use
python cookbook/90_models/ollama/chat/tool_use.py

# Structured output
python cookbook/90_models/ollama/chat/structured_output.py
```

### Storage and Memory

Follow the [storage setup](chat/README.md#storage-and-search) first. These examples write to PostgreSQL. The knowledge example downloads a PDF and the database example can search the web.

```shell
# Database storage
python cookbook/90_models/ollama/chat/db.py

# Knowledge base
python cookbook/90_models/ollama/chat/knowledge.py

# Memory
python cookbook/90_models/ollama/chat/memory.py
```

### Vision

```shell
# Pull vision model first
ollama pull llama3.2-vision

python cookbook/90_models/ollama/chat/image_agent.py
```

### Model Demos

Pull each script's model first. The Qwen script needs `yfinance` and fetches market data from Yahoo Finance.

```shell
python cookbook/90_models/ollama/chat/demo_deepseek_r1.py
python cookbook/90_models/ollama/chat/demo_qwen.py
python cookbook/90_models/ollama/chat/demo_phi4.py
```

---

## Responses API Examples

The `responses/` folder contains examples using the OpenAI-compatible Responses API (requires Ollama v0.13.3+).

### Basic Usage

```shell
ollama pull gpt-oss:20b
# Basic
python cookbook/90_models/ollama/responses/basic.py
```

### Tools and Structured Output

```shell
# Tool use
python cookbook/90_models/ollama/responses/tool_use.py

# Structured output
python cookbook/90_models/ollama/responses/structured_output.py
```
