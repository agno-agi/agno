# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported each script without credentials. Imports wrote no files and printed nothing. Intercepted SDK requests before transmission and returned simulated responses.

**Result:** Checked the Requesty endpoint, model IDs and response handling. Live access, pricing, model availability and answer quality remain unverified.

- [basic.py](basic.py) sent one request per invocation with all four combinations of sync, async and streaming.
- [tool_use.py](tool_use.py) streamed a tool call in both sync and async modes and returned simulated search results to the model.
- [structured_output.py](structured_output.py) parsed valid movie data and surfaced invalid responses.
- [retry.py](retry.py) reproduced repeated HTTP 503s before the fix. The SDK and Agno together made twelve attempts or three with the flag. After the fix, four attempts exhausted the budget and `--no-retries` made one attempt. A 503 followed by success took two attempts. A 400 stopped immediately. Waits were simulated.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
