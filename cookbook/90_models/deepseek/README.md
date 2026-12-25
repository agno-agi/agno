# DeepSeek Cookbook

[DeepSeek](https://api-docs.deepseek.com/) provides an OpenAI-compatible API. Agno's
`DeepSeek` model defaults to `deepseek-v4-flash`.

## Models

| Model id | Description |
|---|---|
| `deepseek-v4-flash` | Fast V4 model (default), 1M context. Hybrid: thinking + non-thinking. |
| `deepseek-v4-pro` | Flagship V4 model, 1M context. Hybrid: thinking + non-thinking. |

Thinking mode is **enabled by default** for V4 models, so the model returns
`reasoning_content` out of the box. Control it with the `use_thinking` flag:
`DeepSeek(id="deepseek-v4-flash", use_thinking=False)` turns it off,
`use_thinking=True` forces it on.

For demanding agent tasks, set `reasoning_effort="max"` (valid values: `high`, `max`).
While thinking mode is active, `temperature`, `top_p`, `presence_penalty` and
`frequency_penalty` are ignored by the API.

### Deprecated model ids

DeepSeek [announced retirement](https://api-docs.deepseek.com/news/news260424/) of the earlier names. Use the current IDs for new scripts.

| Legacy id | Maps to |
|---|---|
| `deepseek-chat` | non-thinking mode of `deepseek-v4-flash` |
| `deepseek-reasoner` | thinking mode of `deepseek-v4-flash` |

## Setup

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `DEEPSEEK_API_KEY`

```shell
export DEEPSEEK_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

## Examples

The [movie pitch](structured_output.py) makes one request. Check the title, cast and ending against the prompt. Use `--adapter-default` on a separate run to let Agno choose the response format. Both modes request a JSON object with this adapter. The script checks the parsed `MovieScript` before printing it.

[Thinking mode](thinking_mode.py) accepts `--thinking default`, `on` or `off`. Compare one run at a time. [Web search](tool_use.py) uses a complete response by default. Add `--async-stream` for asynchronous streaming. Search queries can reach external services and prompt extra model calls. Check the dates and cited sources.

Run `basic.py` from the repository root. The default streams a single story. Use `--async` for the asynchronous client, `--no-stream` for a complete reply, or both. Change the setting and compare the ending.

Model requests may incur charges. Check the safety rule at each river crossing in the puzzle.

```shell
# Stream a single story
python cookbook/90_models/deepseek/basic.py

# Tool use
python cookbook/90_models/deepseek/tool_use.py

# Structured output
python cookbook/90_models/deepseek/structured_output.py

# Reasoning agent (thinking mode)
python cookbook/90_models/deepseek/reasoning_agent.py

# Thinking with two local tools. Check for a 12-seat shortfall. Model requests can incur charges.
python cookbook/90_models/deepseek/thinking_tool_calls.py

# Compare the default max setting with high in separate runs
python cookbook/90_models/deepseek/reasoning_effort.py
python cookbook/90_models/deepseek/reasoning_effort.py --effort high

# Toggling thinking mode on/off
python cookbook/90_models/deepseek/thinking_mode.py

# SDK retries are off. Add --no-retries to allow only one attempt.
python cookbook/90_models/deepseek/retry.py deepseek-v4-flash
```
