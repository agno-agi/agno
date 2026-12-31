# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported each script without credentials. Imports wrote no files and printed nothing. Intercepted SDK requests before transmission and returned simulated responses. Loaded cached Cerebras SDKs (2.0.0 and 1.91.0). Demo checks used the development LanceDB package.

**Result:** Checked the native Cerebras endpoint, model IDs and response handling. Live access, pricing, model availability and answer quality remain unverified.

- [basic.py](basic.py) sent one request per invocation with all four combinations of sync, async and streaming.
- [tool_use.py](tool_use.py) handled a tool call in all four modes and returned simulated search results to the model.
- [oss_gpt.py](oss_gpt.py) completed a second search task with a simulated tool result.
- [db.py](db.py) reused the meeting details in a second request. Each run started with fresh SQLite storage.
- [knowledge.py](knowledge.py) indexed and retrieved the recipe twice using temporary LanceDB stores and simulated OpenAI embeddings.
- [structured_output.py](structured_output.py) parsed valid movie data and surfaced invalid responses.
- [retry.py](retry.py) reproduced repeated HTTP 503s before the fix. The SDK made three attempts with and without the flag. After the fix, four attempts exhausted the budget and `--no-retries` made one attempt. A 503 followed by success took two attempts. A 400 stopped immediately. Waits were simulated.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. Initial tests used stand-ins for missing SDK imports. A second run used locally cached SDKs (Cerebras 2.0.0 and 1.91.0). Each script serialized a request to the expected endpoint. The transport stopped before sending it. Agent responses were simulated.

| Script | Status | Observed offline |
| --- | --- | --- |
| [oss_gpt.py](oss_gpt.py) | PASS | Search ran once and returned its fixture to the agent before the final reply. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `oss_gpt.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script for both output modes. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** Validated strict and guided schema settings. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/cerebras/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/cerebras/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
