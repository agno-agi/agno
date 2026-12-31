# TEST_LOG

## 2026-12-24 · Cloud provider guides

**Status:** PASS for offline checks in development and demo.

**Description:** Imported the scripts listed below in empty working directories with credentials removed. No script wrote to its directory or started a request on import. Ran the main blocks with temporary state, fixture credentials and intercepted provider calls. No live service was tested.

**Result:**

- `basic.py` and `tool_use.py` each selected one mode per invocation across sync, async and both streaming options. The search fixture returned a source that reached the follow-up provider call.
- `basic.py --model` selected the alternate Llama ID. `image_agent_bytes.py` passed a JPEG data URL with the test image bytes.
- `structured_output.py` accepted a valid movie and rejected both malformed and failed replies.
- `db.py` saved two turns and included the room and prior answer on the second request. Repeated twice with fresh temporary SQLite databases.
- `knowledge.py` retrieved the simmer time and rice pairing from a temporary LanceDB index with fixture vectors. Demo used the development installation of LanceDB.

Loaded ibm-watsonx-ai 1.9.1 from the local package cache. Checked the client constructor and chat signatures and intercepted calls before authentication. The adapter used the test project, region and model ID.
All image and document inputs used synthetic bytes.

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

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The optional SDK was unavailable. An adapter stand-in exercised the script and Agno run logic. The actual provider adapter remains unverified. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/ibm/watsonx/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/ibm/watsonx/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
