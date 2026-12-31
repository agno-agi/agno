# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### 2026-12-24 · SuperGrok sign-in

**Status:** PASS (offline, development and demo)

**Description:** Intercepted device login, token exchange and Responses requests with simulated credentials and a temporary SQLite directory. Imports wrote no files. Missing or invalid encryption keys and a configured xAI API key stopped the scripts before login.

| Script | Observed |
| --- | --- |
| [Device login](oauth_device_login.py) | Denial stopped the run. Approval made one story request and a fresh token manager could read the saved session. |
| [Chat sign-in](oauth_chat_signin.py) | Missing OpenAI credentials stopped setup. Pending and denied approvals sent no story. A second run reused the stored session. |
| [Per-user sign-in](oauth_multi_user.py) | The simulated xAI endpoint received Alice’s token, Bob’s token and then Alice’s again. An unsigned third user had no access. |

Additional error checks confirmed that empty results or failed sign-in tools stop both chat examples before a story request.

No real account, browser approval, refresh, model access or billing was tested.

## Earlier results

### oauth_device_login.py

**Status:** PASS

**Description:** SuperGrok device-flow sign-in run end to end with a real
subscription: verification URL and code printed, browser approval completed,
token stored encrypted on SQLite, and one agent response in each syntax
(model class and xai-responses string) with the system message accepted as
role developer. Also verified through an AgentOS server with XAI_API_KEY
removed from the process environment: chat completed via API and streaming
UI, and again after a server restart with no re-login. The env-gated live
suite passed 3/3 (forced refresh with rotation persist, live /v1/responses
call, catalog fetch).

**Result:** PASS. Pending-poll approval timing not measured (RFC state
machine is unit-covered); in-place margin refresh not observable within the
6h token lifetime — the forced-refresh path is covered by the live suite.

---

### oauth_chat_signin.py

**Status:** PASS

**Description:** Two-agent chat sign-in run end to end from a signed-out store
with XAI_API_KEY unset. Turn one dispatched sign_in_with_supergrok and returned
the approval URL and user code into the conversation; the sign-in was approved
in the browser; turn two dispatched check_supergrok_login and stored the token
encrypted on SQLite at the deployment slot. The Grok agent then answered on that
session, and the string-syntax variant answered again through a model resolved
from the registry rather than constructed directly. The same two-agent shape was
also driven through an AgentOS server over HTTP, where both tool calls and the
approval link appear in the run response.

**Result:** PASS. The two-agent split is required, not stylistic: a single agent
whose model is xAIResponses cannot reach the sign-in tool, because dispatching it
takes an inference call and that call is the one with no credential. Verified
before the reshape - the run returned status error with an empty tool list.

---

### oauth_multi_user.py

**Status:** PASS

**Description:** Per-user sign-in run end to end from an empty store with
XAI_API_KEY unset. The first user signed in and their token was stored under
their own user_id, with the per-user success message rather than the
deployment-wide one; their question then ran on that token. A second user, with
no row of their own and no deployment slot to fall back to, was refused with the
drafted no-token message and no request reached the provider. That user then
signed in, received their own row, and their question ran on their own token.

require_user_token was exercised separately against a seeded deployment slot,
both ways: an unknown user succeeded through the fallback with the flag off, and
with the flag on was refused at request assembly - no bearer on the wire - with
the drafted message. A user with a row of their own still succeeded with the
flag on, and a caller passing no user_id was still served by the deployment
slot, since an unidentified caller has requested no per-user guarantee. The
deployment slot was seeded from an existing row for that check, so the flag was
the only variable between the two outcomes.

**Result:** PASS for token selection and refusal policy. Billing isolation
between two SuperGrok subscriptions is NOT proven and cannot be from this
machine - it needs a second account. What is proven is which token each request
carries, checked at the outgoing Authorization header. Storage note: per-user
tokens require a database, since one token file holds one session; a per-user
sign-in against a database that cannot store tokens keeps the token in memory
for the process and says so.

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `live_search_agent.py` | PASS | Captured one prompt with the configured model. |
| `live_search_agent_stream.py` | PASS | Captured one prompt with the configured model. |
| `reasoning_agent.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent.py` | PASS | Checked image path in the agent input. |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_agent_with_memory.py` | PASS | Checked image path in the agent input. The follow-up included the first answer. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `finance_agent.py` | PASS | The price, fundamentals, analyst and news tools were registered. No external data was fetched. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_agent_with_memory.py](image_agent_with_memory.py) | PASS (offline) | The request referenced the correct bundled file. The second turn included the previous answer. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/xai/finance_agent.py` — Five simulated Yahoo Finance lookups supplied company details, price, fundamentals, analyst views and a headline to the final Grok request.
- `python cookbook/90_models/xai/live_search_agent.py` — The Responses request enabled hosted search. Tested a returned citation URL and the no-citation fallback.
- `python cookbook/90_models/xai/live_search_agent_stream.py` — The Responses stream supplied a text delta and a citation annotation. Both appeared in the output.
- `python cookbook/90_models/xai/reasoning_agent.py` — Ran the local planning and analysis tools and five simulated finance lookups. Checked the printed list of tool names.

## 2026-12-24 · Provider guides

Development and demo environments both passed the imports and commands below with local responses, a temporary working directory and network access blocked. The command format is `python cookbook/90_models/xai/FILE.py` with one option combination per run. Direct runs can incur charges. The tests used the OpenAI SDK with intercepted xAI requests and local search and quote fixtures. No remote image was fetched. Credentials, live data, provider access and response quality remain unverified.

| Script | Modes checked | Status | Observed offline |
| --- | --- | --- | --- |
| [basic.py](basic.py) | default, `--stream`, `--async`, `--async --stream` | PASS | One request per invocation across all four modes. |
| [tool_use.py](tool_use.py) | default, `--stream`, `--async`, `--async --stream` | PASS | All four modes called web search and supplied the result to the model. |
| [image_search.py](image_search.py) | default, `--jpeg path/to/landmark.jpg` | PASS | Both the public URL and a local JPEG reached the request. Both paths exercised the web tool. The URL was never fetched. |
| [structured_output.py](structured_output.py) | default | PASS | The response parsed into a MovieScript. |
| [reasoning_agent.py](reasoning_agent.py) | default | PASS | Planning, quote and analysis tools ran. The quoted value reached the next request. |
| [live_search_agent.py](live_search_agent.py) | default, `--x-search` | PASS | The Responses endpoint received web search alone and with X search enabled. The citation appeared in the output. |
| [live_search_agent_stream.py](live_search_agent_stream.py) | default, `--x-search` | PASS | Both tool selections used the Responses stream. The fixture citation reached the terminal. |
