# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_with_memory.py` | PASS | The local receipt existed and the follow-up included the first answer. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent.py` | PASS | Checked image path in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_agent_with_memory.py](image_agent_with_memory.py) | PASS (offline) | The request referenced the correct bundled file. The second turn included the previous answer. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object mode. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

### basic.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/cometapi/basic.py` in development and demo against a simulated gateway using the provider adapter.

**Result:** Each of the four sync, async and streaming combinations sent one prompt to the configured endpoint and displayed the reply.

---

### tool_use.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/cometapi/tool_use.py` in development and demo against a simulated gateway using the provider adapter.

**Result:** Each of the four modes made one simulated search and passed the result back to the model. No external traffic was sent.

---

### multi_model.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/cometapi/multi_model.py` in development and demo against a simulated gateway using the provider adapter.

**Result:** The adapter sent an identical question to two different model IDs. Duplicate IDs stopped before any request.

---

### list_models.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/cometapi/list_models.py` in both environments with simulated catalog responses.

**Result:** The adapter sorted two model IDs. An empty response ended with an explanation. The live endpoint and catalog format remain unverified.

---
