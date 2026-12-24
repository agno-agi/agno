# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `pdf_agent_bytes.py` | PASS | Checked PDF bytes in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The demo interpreter loaded the provider adapter. The development interpreter used a stand-in for the missing SDK. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_agent_bytes.py](pdf_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
