# TEST_LOG

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. Initial tests used stand-ins for missing SDK imports. A second run used locally cached SDKs (Cohere 7.4.0). Each script serialized a request to the expected endpoint. The transport stopped before sending it. Agent responses were simulated.

| Script | Status | Observed offline |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS | The adapter formatted placeholder image bytes as JPEG. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated sample scripts on both the sync and async paths. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent.py` | PASS | Checked image URL in the agent input. |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_agent_local_file.py` | PASS | Checked image path in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The optional SDK was unavailable. An adapter stand-in exercised the script and Agno run logic. The actual provider adapter remains unverified. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_agent_local_file.py](image_agent_local_file.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** Validated synchronous and asynchronous calls. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/cohere/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/cohere/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/cohere/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Offline replay

Both development and demo environments used real Agno adapters and SDKs with simulated HTTP responses. Network access was blocked. Optional packages came from the local cache. No live provider or model availability checks. The command-line examples also printed `--help` with the optional SDKs hidden.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | One request per mode. Verified the prompt and streaming flag. Checked sync and async with streaming on and off. |
| `tool_use.py` | PASS | The model called `web_search` and received the fixture result before answering. Checked sync and async with streaming on and off. |
| `structured_output.py` | PASS | Parsed the fixture response into a movie script and checked the printed JSON. Checked sync and async. |
| `image_agent.py` | PASS | Verified the fixture JPEG in the request. A 404 or HTML response stopped before the model call. |
| `image_agent_local_file.py` | PASS | Verified the bundled JPEG in the model request. |
| `image_agent_bytes.py` | PASS | Verified the bundled JPEG in the model request. |
| `db.py` | PASS | Read back two turns and checked the room in the follow-up. |
| `knowledge.py` | PASS | Found the recipe in the request using real LanceDB with fixed embeddings. |
| `memory.py` | PASS | Read back the stored preference and summary and checked the second session’s prompt. |
| `retry.py` | PASS | Ran both retry settings on successful requests. No delay or failure simulation. |
