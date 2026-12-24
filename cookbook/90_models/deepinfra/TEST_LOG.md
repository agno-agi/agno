# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Gateway examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported 4 examples in separate empty directories without credentials, output or generated files. Used the [README](README.md) entry points with fixture data and intercepted provider HTTP requests. No live credentials, network calls or external services were used. The OpenAI SDK was 3.76.1 in development and 3.6.0 in demo.

**Result:**

- [basic.py](basic.py) Sent one `microsoft/phi-4` request in each of the four sync, async and streaming combinations. `--events` printed the text chunk and raised on a simulated HTTP 400. Incompatible flags stopped before any request.
- [tool_use.py](tool_use.py) Exercised all four modes with a web search fixture. Its result appeared in the second DeepInfra request.
- [json_output.py](json_output.py) Requested a JSON object and validated the movie script. Malformed data and an HTTP 400 both raised errors.
- [retry.py](retry.py) Used the chosen model and configured three retries or none. The first success and a terminal HTTP 400 each sent one request.

### tool_use.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/90_models/deepinfra/tool_use.py` after the [provider setup](README.md). Exercise sync and async search with and without streaming.

**Result:** Two rounds of each mode in development and demo sent `deepseek-ai/DeepSeek-V4-Flash-0731` through the provider SDK. Each run offered only web search, limited the search to three results and sent the fixture result back to the model. Model replies and search results were simulated. Live access, tool selection and answer quality remain unverified.

---

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [json_output.py](json_output.py) | PASS | Validated the typed pitch and rejected missing fields and a provider error. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `json_output.py` | PASS | Validated a sample movie pitch and rejected an incomplete object. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.
