# TEST_LOG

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
