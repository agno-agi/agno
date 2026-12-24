# TEST_LOG

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Hosted model examples

**PASS offline** in the development and demo environments. Each script imported in a fresh process without credentials or optional SDKs. All available `--help` commands ran. Real Agno and OpenAI clients used local fixtures for provider responses, web searches and embeddings. Network access was blocked. SDK retries were disabled during the error simulations. No live model or availability checks.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the model, endpoint and one request in each of the four modes. |
| `tool_use.py` | PASS | Checked all four modes. The agent requested up to three web results and received the fixture result. |
| `retry.py` | PASS | Both settings passed. Simulated 400 and 404 stopped immediately. A 429 followed by 503 recovered on the third attempt. Four 503s exhausted retries after simulated 1, 2 and 4 second waits. With retries disabled the first 503 stopped the run. |
