# TEST_LOG

## 2026-12-24 · Provider guides

**Status:** PASS for the offline checks below in development and demo.

**Description:** Imported each listed file from an empty directory with
credentials removed and network access blocked. No import started a model
request or wrote to the working directory. Runs used temporary state,
test credentials and fixture replies. No live model or service was tested.

**Result:**

- `basic.py` and `tool_use.py` exercised sync, async and both streaming
  modes. Each invocation ran one mode. Tool requests used a local search
  fixture and passed the result back for the answer.
- `db.py` twice saved two turns in a fresh SQLite database. Each follow-up
  included the room and first answer. The database directory disappeared on exit.
- `knowledge.py` retrieved the cooking time and rice pairing from a real
  temporary LanceDB index with fixture vectors. The demo run loaded LanceDB
  from the development environment.
- `async_client.py` used a caller-managed Bedrock client and closed it on
  success and simulated failure.
- `structured_output.py` validated a movie and rejected malformed and failed
  responses. `image_agent_bytes.py` passed fixture bytes in a JPEG image block.

Converse and ConverseStream calls were intercepted at the SDK boundary.
The AWS SDKs came from the local package cache, including boto3 1.40.61 and
aioboto3 15.5.0. No AWS account access was attempted.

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
