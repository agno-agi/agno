# TEST_LOG

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | All four invocation modes sent one prompt to the default route. |
| [tool_use.py](tool_use.py) | PASS | All four invocation modes used the default route. A simulated web search result reached the model. |

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
