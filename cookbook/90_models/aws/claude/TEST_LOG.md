# TEST_LOG

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. The development runtime used locally cached AWS dependencies. Both imports ran without the extra packages. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [adaptive_thinking.py](adaptive_thinking.py) | PASS | `us.anthropic.claude-sonnet-4-6` | Checked the US profile, region, temporary session token, adaptive thinking and high effort with both a full response and a framed stream. |
| [append_trailing_user_message.py](append_trailing_user_message.py) | PASS | `us.anthropic.claude-sonnet-4-6` | The assistant-ending input gained the default or custom user turn. A refused request surfaced. |

---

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

Intercepted signed SDK requests to the Bedrock Runtime endpoint. Checked the
inference profile, temporary session token and parsing of streamed AWS events.
The AWS SDKs came from the local package cache, including boto3 1.40.61 and
aioboto3 15.5.0. No AWS account access was attempted.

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
| `image_agent.py` | PASS | Checked image path in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The demo interpreter loaded the provider adapter. The development interpreter used a stand-in for the missing SDK. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/aws/claude/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/aws/claude/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
