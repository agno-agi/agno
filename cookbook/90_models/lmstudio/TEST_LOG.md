# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Local model examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every listed script in an empty directory without credentials. No requests, output or working-directory files on import. Ran the main blocks with test credentials and intercepted HTTP requests. No local model server, hosted service or external tool was contacted.

**Result:**

- `basic.py` and `tool_use.py` ran with and without streaming. Both accepted a custom model ID. The search fixture reached the second request.
- `image_agent.py` sent fixture JPEG bytes with both the default and selected vision model IDs. A failed download stopped before inference.
- `structured_output.py` parsed a typed movie script and rejected malformed output and a simulated request failure.
- `db.py` ran twice with fresh temporary SQLite databases. Each second request included the room and the first reply. Both turns were saved.
- `memory.py` created a lunch summary and saved a food preference through a tool call. Dinner received the preference without the lunch transcript. Temporary SQLite state disappeared on exit.
- `knowledge.py` intercepted OpenAI embedding calls and retrieved the recipe from temporary LanceDB. The cooking time and rice pairing reached the model. Demo used development’s LanceDB.
- `retry.py` passed the chosen model ID and configured three retries or none. These checks covered a successful first call.

OpenAI SDK 3.76.1 in development and 3.6.0 in demo. Chat requests used the local LM Studio URL.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS | An image fixture reached the local request as JPEG. An HTTP 404 stopped before inference. |

## 2026-12-24 · Offline checks

`python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/90_models/lmstudio --recursive` passed. Ruff and mypy passed for the examples below.

A Python 3.12 check used `runpy.run_path` to import each file and execute its main block. Imports made no requests. The check constructed real agents and models, blocked network access, and substituted responses, storage and downloads. Live model output and external services remain unverified.

| Example | Status | Offline result |
| --- | --- | --- |
| `db.py` | PASS | Two prompts used one agent with in-memory storage standing in for PostgreSQL. |
| `image_agent.py` | PASS | A simulated Wikimedia response supplied image bytes to the model. |
| `knowledge.py` | PASS | The script attempted a recipe PDF insert and then asked one question. Both calls used fixtures. |
| `memory.py` | PASS | Four turns reused the same agent, with memory and summary reads replaced by fixtures. |
| `retry.py` | PASS | Verified the invalid model ID, three retries and exponential backoff configuration. |
| `structured_output.py` | PASS | A typed sample movie script printed as JSON. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/lmstudio/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/lmstudio/knowledge.py` — Fixed embeddings and a simulated search tool call brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/lmstudio/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
