# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Portkey examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every script below in an empty directory without credentials, output or working-directory files. Exercised the [README](README.md) entry points with real adapters, test credentials and intercepted requests. No gateway, external service or search engine was contacted.

**Result:** The SDK received the workspace model ID and explicit gateway key. The serialized requests included the Portkey API key header and no virtual key. Missing required environment values stopped before HTTP. Both environments used the locally cached portkey-ai 2.3.4 wheel.

- [basic.py](basic.py) Sync and async calls, each with and without streaming, made one request per invocation.
- [tool_use.py](tool_use.py) All four modes offered only web search. The tool requested up to three results and sent the fixture result back to the model.
- [fallback.py](fallback.py) Serialized one gateway request with both model IDs in order and the fallback strategy. Identical model IDs and a conflicting virtual key stopped before the request. Gateway failover was not exercised.
- [structured_output.py](structured_output.py) Sent a JSON Schema request and parsed a typed movie script. Malformed JSON and a simulated HTTP 400 each raised errors.
- [retry.py](retry.py) Verified the supplied model ID and three configured retries or none. The first success and a terminal HTTP 400 each used one request.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
