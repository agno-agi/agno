# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Offline replay

Both development and demo environments used real Agno adapters and SDKs with simulated HTTP responses. Network access was blocked. Optional packages came from the local cache. No live provider or model availability checks.

| Script | Status | Observation |
| --- | --- | --- |
| `retry.py` | PASS | Ran both retry settings on successful requests. No delay or failure simulation. |
