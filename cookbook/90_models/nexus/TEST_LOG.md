# TEST_LOG

### tool_use.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/90_models/nexus/tool_use.py` after the [provider setup](README.md). Exercise sync and async search with and without streaming.

**Result:** Two rounds of each mode in development and demo sent `anthropic/claude-sonnet-4-6` through the provider SDK. Each run offered only web search, limited the search to three results and sent the fixture result back to the model. The loopback route and placeholder bearer matched the example gateway. Model replies and search results were simulated. Live access, tool selection and answer quality remain unverified.

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.
