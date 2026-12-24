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

## Sign in with SuperGrok

Use an eligible subscription with access to Grok 4.3. In a separate terminal, activate your Python environment at the repository root. Leave `XAI_API_KEY` unset to prevent fallback to API billing. Generate a key once and keep it in your secret store.

```bash
uv pip install -e libs/agno openai sqlalchemy cryptography
unset XAI_API_KEY
export XAI_TOKEN_ENCRYPTION_KEY="$(python -c 'from agno.utils.encryption import generate_encryption_key; print(generate_encryption_key())')"
```

Restore that key in later shells. Each script uses its own local SQLite file under `tmp/`. Keep the key, database, approval link and code private. Approve only the request you initiated, after checking the displayed code against your browser.

### Approve from a terminal

[Device login](oauth_device_login.py) starts a fresh approval each time. It polls until you approve, decline or the code expires. After approval Grok writes one two-sentence story.

```bash
python cookbook/90_models/xai/oauth_device_login.py
```

### Sign in from a conversation

Set `OPENAI_API_KEY` for access to `gpt-6.1-terra` before running either example below. OpenAI runs the sign-in tool calls, which can incur charges. Grok writes the story. The sign-in agent stops after each tool call and displays the result directly. Press Enter after approval. A valid stored session skips that prompt.

```bash
python cookbook/90_models/xai/oauth_chat_signin.py
```

### Keep two accounts separate

[Per-user sign-in](oauth_multi_user.py) uses separate sign-in and story sessions per user. Run one account at a time. Choose the matching browser account for each approval. Rerun Alice’s command to try her saved token.

```bash
python cookbook/90_models/xai/oauth_multi_user.py alice
python cookbook/90_models/xai/oauth_multi_user.py bob
```

The names are local examples. A deployed application must authenticate its users and pass a trusted, nonempty `user_id`. For identified users, `require_user_token=True` prevents fallback to a shared subscription.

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

## Limit retries

Use your API key in the original terminal. The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/xai/retry.py grok-4.5
```
