# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Checked the web search tool registration. No search ran. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object mode. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/siliconflow/tool_use.py` — Checked the global endpoint and model selection. Three results were requested and the fixture headline reached the model. Missing model ID stopped before sending.

## 2026-12-24 · Hosted model examples

**PASS offline** in the development and demo environments. Each script imported in a fresh process without credentials or optional SDKs. All available `--help` commands ran. Real Agno and OpenAI clients used local fixtures for provider responses, web searches and embeddings. Network access was blocked. SDK retries were disabled during the error simulations. No live model or availability checks. Each command ran with both `--region global` and `--region china`. Missing or invalid regions stopped before sending.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the model, endpoint and one request in each of the four modes. |
| `tool_use.py` | PASS | Checked all four modes. The agent requested up to three web results and received the fixture result. Missing model ID stopped before sending. |
| `structured_output.py` | PASS | Parsed the fixture response into a movie script and checked the printed JSON. Verified JSON object mode. |
| `retry.py` | PASS | Both settings passed. Simulated 400 and 404 stopped immediately. A 429 followed by 503 recovered on the third attempt. Four 503s exhausted retries after simulated 1, 2 and 4 second waits. With retries disabled the first 503 stopped the run. |
