# xAI Cookbook

Run from the Agno repository root in an activated environment. Set `XAI_API_KEY` for an account with access to the model you choose. Model requests and hosted tools can incur charges.

## Ask for one story

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/xai/basic.py
```

Add `--stream` to print the answer as it arrives or `--async` to use the async client. Combine the flags to stream asynchronously. Each invocation asks for one story.

## Compare client and hosted search

[Web search](tool_use.py) runs a search tool in your application. It sends a query to a search service and returns results to Grok 4.5. Check the reporting date and link. Use the same mode flags as above. For hosted search, see [xAI Responses](#search-the-web-with-xai-responses).

```bash
uv pip install ddgs
python cookbook/90_models/xai/tool_use.py --async --stream
```

## Look up a landmark

[Image search](image_search.py) sends a public image URL to Grok. To upload bytes instead, add `--jpeg path/to/landmark.jpg` with a JPEG you have permission to share. Web search receives the landmark name. Check the source and its date.

```bash
uv pip install ddgs
python cookbook/90_models/xai/image_search.py
```

The next examples send a bundled receipt to xAI. Compare the returned totals with the printed amount.

### Read a local receipt image

```shell
python cookbook/90_models/xai/image_agent.py
```

### Read the same receipt from image bytes

```shell
python cookbook/90_models/xai/image_agent_bytes.py
```

### Split the receipt total in a follow-up question

```shell
python cookbook/90_models/xai/image_agent_with_memory.py
```

## Run Agent with SuperGrok sign-in (no API key)

Sign in with a SuperGrok subscription through the OAuth device flow instead of
setting `XAI_API_KEY`. The device flow stores the encrypted token in SQLite under `tmp/`. Install `sqlalchemy` and `cryptography` and keep the same encryption key across runs.

```shell
export XAI_TOKEN_ENCRYPTION_KEY="your-encryption-key"
```

Generate a key with `python -c "from agno.utils.encryption import generate_encryption_key; print(generate_encryption_key())"`

```shell
python cookbook/90_models/xai/oauth_device_login.py
```

## Run Agent with SuperGrok sign-in from chat

Sign in from inside the conversation instead of the terminal: a sign-in agent
hands the user an approval link on one turn and finishes the sign-in on the
next, and a Grok agent then answers on the subscription. Two agents, because an
agent cannot sign in to the model it is already running on - so the sign-in
agent runs on a model that does not need the SuperGrok session. Use this for
chatbots and web UIs.

```shell
export OPENAI_API_KEY="your-api-key"
export XAI_TOKEN_ENCRYPTION_KEY="your-encryption-key"
```

```shell
python cookbook/90_models/xai/oauth_chat_signin.py
```

## Run Agents with per-user SuperGrok sign-in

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

Use `XAI_API_KEY` for access to Grok 4.6 and the hosted web search tool. Model and search requests can incur charges. Add `--x-search` to either command to enable X search alongside web search. Run one example and compare the publication dates with the cited reports.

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
