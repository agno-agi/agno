# LiteLLMOpenAI Cookbook

> Note: Fork and clone this repository if needed
### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `LITELLM_API_KEY`
Use `LITELLM_API_KEY` for the client. The proxy needs separate credentials for the upstream provider.

```shell
export LITELLM_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai 'litellm[proxy]' ddgs duckdb yfinance agno
```

### 4. Start the proxy server

```shell
litellm --model gpt-5.6-luna --host 127.0.0.1 --port 4000
```
or, if you want to use some other model like from Anthropic
```shell
litellm --model claude-3-sonnet-20240229 --host 127.0.0.1 --port 4000
```

### 5. Run basic Agent

```shell
python cookbook/90_models/litellm_openai/basic.py
```

### 6. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/litellm_openai/tool_use.py
```

### 7. Transcribe a recording

Run this example against a local proxy serving `gpt-audio` on port 4000. The proxy forwards the sample MP3 to OpenAI and can incur charges. Start it in one terminal with `OPENAI_API_KEY` set.

```shell
litellm --model gpt-audio --host 127.0.0.1 --port 4000
```

In a second terminal, run the example from the repository root. Compare the transcript with the one-sentence summary.

```shell
python cookbook/90_models/litellm_openai/audio_input_agent.py
```
