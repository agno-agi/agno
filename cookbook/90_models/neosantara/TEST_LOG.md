# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object mode. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

### basic.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/neosantara/basic.py` in development and demo against a simulated gateway using the provider adapter.

**Result:** Each of the four sync, async and streaming combinations sent one prompt to the configured endpoint and displayed the reply.

---

### tool_use.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/neosantara/tool_use.py` in development and demo against a simulated gateway using the provider adapter.

**Result:** Each of the four modes made one simulated search and passed the result back to the model. No external traffic was sent.

---
