# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Gateway examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported 7 examples in separate empty directories without credentials, output or generated files. Used the [README](README.md) entry points with fixture data and intercepted provider HTTP requests. No live credentials, network calls or external services were used. The OpenAI SDK was 3.76.1 in development and 3.6.0 in demo.

**Result:**

- [basic.py](basic.py) Verified the project URL ending in `/book/v1/chat/completions`, the configured model ID and a single reply with and without streaming.
- [agent.py](agent.py) The price tool requested NVDA and TSLA from a Yahoo Finance fixture. Both delivery modes sent the quotes back to the project model.
- [finance_agent.py](finance_agent.py) The fundamentals tool supplied a fixture market cap for TSLA.
- [web_search.py](web_search.py) The simulated search result reached the follow-up request.
- [data_analyst.py](data_analyst.py) Queried real in-memory DuckDB twice in separate runs. Both returned 8.0 and Cloud Station and closed the connection.
- [structured_output.py](structured_output.py) The same project model received JSON object and JSON Schema requests. Validated both replies. Malformed replies and HTTP 400 responses stopped execution.
- [retry.py](retry.py) A supplied model ID reached the project with three retries configured or none. The first success and a terminal HTTP 400 each sent one request.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [data_analyst.py](data_analyst.py) | PASS | DuckDB returned 8 and Cloud Station at 9 with external access off and settings locked. |
| [finance_agent.py](finance_agent.py) | PASS | Checked the fundamentals tool with synthetic TSLA data and no price tool. |
| [web_search.py](web_search.py) | PASS | The LangDB request included only web search. The agent received the search result. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `finance_agent.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script for both output modes. |
| `web_search.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `data_analyst.py` | PASS | The agent ran SQL on three local rows. The average was 8.0 and Cloud Station scored above it. The connection closed after success and failure. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object and JSON Schema formats. A simulated HTTP 404 propagated.

**Result:** Validated JSON mode and structured output. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.
