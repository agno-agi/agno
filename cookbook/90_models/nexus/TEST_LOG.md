# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Nexus examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every script below in an empty directory without credentials, output or working-directory files. Exercised the [README](README.md) entry points with real adapters, test credentials and intercepted requests. No gateway, external service or search engine was contacted.

**Result:** The client sent the placeholder bearer token to the loopback gateway path with the configured Claude route. Repeated all three scripts without provider keys. With unrelated OpenAI and Anthropic credentials present, neither key went into the requests.

- [basic.py](basic.py) Sync and async calls, each with and without streaming, made one request per invocation.
- [tool_use.py](tool_use.py) All four modes offered only web search. The tool requested up to three results and sent the fixture result back to the model.
- [retry.py](retry.py) Verified the supplied model ID and three configured retries or none. The first success and a terminal HTTP 400 each used one request.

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
