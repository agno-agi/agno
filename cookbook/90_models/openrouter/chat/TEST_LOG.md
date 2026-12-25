# TEST_LOG

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [tool_use.py](tool_use.py) | PASS | Streamed the provider-qualified model through Chat Completions in both clients. A simulated search result reached the second request. |

---

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `dynamic_model_router.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script for both output modes. |

## 2026-12-24 · Import and provider checks

[Offline checks](../../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_generation.py` | PASS | Checked image and text modalities, intercepted the output write and rejected an empty image result. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object and JSON Schema formats. A simulated HTTP 404 propagated.

**Result:** Validated JSON mode and structured output. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/openrouter/chat/dynamic_model_router.py` — The chat request carried one primary model and two distinct ordered alternatives. Actual failover was not exercised.
- `python cookbook/90_models/openrouter/chat/image_generation.py` — Checked image and text modalities. Inert fixture bytes reached two distinct temporary files. A remote-only result was rejected without downloading it. No images were generated.

## 2026-12-24 · Provider guide checks

**PASS offline** in development and demo environments. Each file imported in a fresh process without credentials or optional model packages. Available `--help` commands also ran. Real Agno adapters and OpenAI clients used simulated HTTP responses with network access blocked. No live provider, model availability or answer quality checks.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the selected model, endpoint and one request in each sync, async and streaming combination. |
