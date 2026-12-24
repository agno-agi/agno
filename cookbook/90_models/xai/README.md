# xAI Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your `XAI_API_KEY`

```shell
export XAI_API_KEY=***
```

### 3. Install libraries

```shell
uv pip install -U openai ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/xai/basic.py
```

### 5. Run with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/xai/tool_use.py
```

### 6. Read a local receipt image

```shell
python cookbook/90_models/xai/image_agent.py
```

### 7. Read the same receipt from image bytes

```shell
python cookbook/90_models/xai/image_agent_bytes.py
```

### 8. Split the receipt total in a follow-up question

```shell
python cookbook/90_models/xai/image_agent_with_memory.py
```

### 9. Run Agent with SuperGrok sign-in (no API key)

Sign in with a SuperGrok subscription through the OAuth device flow instead of
setting `XAI_API_KEY`. The stored token is encrypted with a dedicated key:

```shell
export XAI_TOKEN_ENCRYPTION_KEY=***
```

Generate a key with `python -c "from agno.utils.encryption import generate_encryption_key; print(generate_encryption_key())"`

```shell
python cookbook/90_models/xai/oauth_device_login.py
```

### 10. Run Agent with SuperGrok sign-in from chat

Sign in from inside the conversation instead of the terminal: a sign-in agent
hands the user an approval link on one turn and finishes the sign-in on the
next, and a Grok agent then answers on the subscription. Two agents, because an
agent cannot sign in to the model it is already running on - so the sign-in
agent runs on a model that does not need the SuperGrok session. Use this for
chatbots and web UIs.

```shell
export OPENAI_API_KEY=***
export XAI_TOKEN_ENCRYPTION_KEY=***
```

```shell
python cookbook/90_models/xai/oauth_chat_signin.py
```

### 11. Run Agents with per-user SuperGrok sign-in

Several people share one deployment and each spends their own subscription. The
token is stored under the user_id the run carries, and the model resolves that
user's token per request. A user who has not signed in falls back to the
deployment's own session; `require_user_token=True` on the model refuses that
fallback and requires everyone to sign in first. Per-user tokens need a
database - one token file cannot hold a session each. Same two keys as above:

```shell
python cookbook/90_models/xai/oauth_multi_user.py
```

## Search the web with xAI Responses

Use `XAI_API_KEY` for access to Grok 4.6 and the hosted web search tool. Model and search requests can incur charges. Run one example and compare the publication dates with the cited reports.

```sh
python cookbook/90_models/xai/live_search_agent.py
python cookbook/90_models/xai/live_search_agent_stream.py
```

[Read the completed result](live_search_agent.py) to inspect returned source URLs or see when none were supplied. [Stream the same request](live_search_agent_stream.py) to see the answer as it arrives. Citations depend on the provider’s response.

## Compare reports with tool use

Both examples use Grok 4.3 and can contact Yahoo Finance for TSLA data. Model requests can incur charges. Quotes may be delayed. Check source dates and distinguish analyst views from company figures.

```sh
uv pip install yfinance
python cookbook/90_models/xai/finance_agent.py
python cookbook/90_models/xai/reasoning_agent.py
```

The [first example](finance_agent.py) streams a briefing. The [second](reasoning_agent.py) gives the model planning and analysis tools and prints the names of the tools it used. Change the ticker and compare the calls.
