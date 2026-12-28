# TEST_LOG

## 2026-12-28 · Provider guide

**PASS** — [Azure OpenAI](openai/basic.py), [classic Foundry](ai_foundry/basic.py) and [Claude on Foundry](claude/basic.py) selected the expected adapter in all four combinations of sync, async and streaming. The classic adapter closed each client. The tool examples sent the scripted search result back to the model. Used installed or locally cached SDKs with simulated requests in development and demo. No live services.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.
