# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported the scripts from empty directories without credentials or local writes. Ran the examples with the OpenAI SDK and intercepted requests before transmission.

**Result:** Verified the endpoint, model and response handling with simulated replies. Missing API keys did not trigger any request. Live model access and answer quality remain unverified.

- [basic.py](basic.py) sent one request in each of the four combinations of sync, async and streaming.
- [retry.py](retry.py) lowered attempts on a repeated 503 from twelve to four and from three to one with `--no-retries`. A 503 followed by success took two requests. A 400 stopped immediately. Delays were simulated.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/sambanova/basic.py` — Each invocation sent a single prompt to the selected Llama model. Both sync and async variants passed with streaming and with buffered replies.
