# TEST_LOG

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
