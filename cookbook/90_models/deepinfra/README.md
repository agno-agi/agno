# DeepInfra Cookbook

Run these examples from the repository root. Replace the API key placeholder with your own value.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `DEEPINFRA_API_KEY`

```shell
export DEEPINFRA_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/deepinfra/basic.py
```

### 5. Search the web with DeepSeek on DeepInfra

Set `DEEPINFRA_API_KEY` for an account with access to `deepseek-ai/DeepSeek-V4-Flash-0731`. This example uses the model from the tool calling guide. Confirm access before running. Model requests can incur charges.

Run the [tool example](tool_use.py) from the repository root. It can send queries to public search services. Look for a Python version, release date and announcement URL. Check the date against the link.

```shell
python cookbook/90_models/deepinfra/tool_use.py
```

The default streams one answer. Append `--async` for the asynchronous client or `--no-stream` for a complete response. Combine both flags to wait for the async answer.

### 6. Validate a JSON movie pitch

JSON mode asks for a JSON object. Pydantic checks the result against `MovieScript`. Look for a list of characters and a short plot. Change the setting and try again. Each request can incur charges.

```shell
python cookbook/90_models/deepinfra/json_output.py
```
