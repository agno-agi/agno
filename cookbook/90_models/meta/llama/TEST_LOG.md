# TEST_LOG

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. Initial tests used stand-ins for missing SDK imports. A second run used locally cached SDKs (Llama 0.6.0). Each script serialized a request to the expected endpoint. The transport stopped before sending it. Agent responses were simulated.

| Script | Status | Observed offline |
| --- | --- | --- |
| [metrics.py](metrics.py) | PASS | Two 10-token assistant messages gave a 20-token run. Provider errors surfaced. |

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_input_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_input_file.py` | PASS | Checked image path in the agent input. |

### 2026-12-24 · `async_knowledge.py`

**PASS** for [offline execution checks](../../TEST_LOG.md#2026-12-24--import-safety-and-reruns). No requests on import. Async indexing added one recipe to LanceDB. The model input included the simmer time and lime zest. The check used a stand-in for the unavailable Llama SDK and substitute embeddings. The initial run, rerun and one failure left no temporary index. Live requests remain unverified.

## 2026-12-24 · Import and provider checks

[Offline checks](../../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. A substitute model stood in for the unavailable Llama SDK. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `metrics.py` | PASS | The tool request and answer each reported 18 synthetic tokens. The run reported 36. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The optional SDK was unavailable. An adapter stand-in exercised the script and Agno run logic. The actual provider adapter remains unverified. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_input_bytes.py](image_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_input_file.py](image_input_file.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/meta/llama/async_knowledge.py` — Fixed embeddings and async insertion and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/meta/llama/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/meta/llama/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/meta/llama/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Offline replay

Both development and demo environments used real Agno adapters and SDKs with simulated HTTP responses. Network access was blocked. Optional packages came from the local cache. No live provider or model availability checks. The command-line examples also printed `--help` with the optional SDKs hidden.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | One request per mode. Verified the prompt and streaming flag. Checked sync and async with streaming on and off. |
| `tool_use.py` | PASS | The model called `get_current_stock_price` with AAPL and received the fixture quote. Checked sync and async with streaming on and off. |
| `structured_output.py` | PASS | Parsed the fixture response into a movie script and checked the printed JSON. |
| `image_input_file.py` | PASS | Verified the bundled JPEG in the model request. |
| `image_input_bytes.py` | PASS | Verified the bundled JPEG in the model request. |
| `image_search.py` | PASS | Checked JPEG bytes and a web tool round trip. Missing paths, invalid extensions and a false JPEG header stopped before the model call. |
| `db.py` | PASS | Read back two turns and checked the room in the follow-up. |
| `knowledge.py` | PASS | Found the recipe in the request using real LanceDB with fixed embeddings. |
| `async_knowledge.py` | PASS | Found the recipe in the request using real LanceDB with fixed embeddings. |
| `memory.py` | PASS | Read back the stored preference and summary and checked the second session’s prompt. |
| `metrics.py` | PASS | Checked the local seat tool and 13 + 13 = 26 fixture tokens. |
