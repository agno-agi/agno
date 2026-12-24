# TEST_LOG

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The demo environment exercised the LiteLLM SDK against simulated HTTP responses. Development checks used stand-ins for the missing SDK imports.

| Script | Status | Observed offline |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | Verified sync and async replies with and without streaming. |
| [basic_gpt.py](basic_gpt.py) | PASS | Streamed a story fixture without sending sampling overrides. |
| [metrics.py](metrics.py) | PASS | Two 10-token assistant messages gave a 20-token run. Provider errors surfaced. |
| [pdf_input_url.py](pdf_input_url.py) | PASS | Reused a single fixture download across two requests. Empty input and both turn failures stopped execution. |
| [reasoning_agent.py](reasoning_agent.py) | PASS | Verified the DeepSeek route and streaming configuration. |
| [tool_use.py](tool_use.py) | PASS | All three modes passed the local ticket price of 24 to the model. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_gpt.py` | PASS | Captured one prompt with the configured model. |
| `reasoning_agent.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script for both output modes. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `audio_input_agent.py` | PASS | Checked audio bytes in the agent input. |
| `image_agent.py` | PASS | Checked image path in the agent input. |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `pdf_input_bytes.py` | PASS | Checked PDF bytes in the agent input. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. The follow-up included the first answer. |
| `pdf_input_url.py` | PASS | Checked PDF URL in the agent input. The follow-up included the first answer. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. LiteLLM 1.83.0 resolved both qualified model IDs to OpenAI. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `memory.py` | PASS | The first answer reached the second request and the saved conversation was printed. |
| `metrics.py` | PASS | The tool request and answer each reported 18 synthetic tokens. The run reported 36. |

## 2026-12-24 · OpenAI routing through LiteLLM

LiteLLM 1.83.0 resolved all ten model settings to OpenAI using its local provider map. Network access was blocked. The examples used real Agno agents and simulated SDK replies, embeddings and URL content. No live model or provider feature was verified.

Each import made zero requests. The nine scripts made 18 simulated requests on the success paths. Injecting errors on all 15 turns showed that Agno can log a provider error and continue to the next prompt. Check the logs even when a script exits successfully. Both temporary storage examples cleaned up after success and failure.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_gpt.py` | PASS | Streamed a simulated answer. |
| `db.py` | PASS | SQLite saved two turns and the second request included the first answer. |
| `image_agent.py` | PASS | Sent the sample receipt as a JPEG data URL. |
| `image_agent_bytes.py` | PASS | Sent the same JPEG data as the file path example. |
| `knowledge.py` | PASS | Retrieved the 11-minute simmer time from a temporary LanceDB index. |
| `pdf_input_local.py` | PASS | Sent PDF bytes from the sample CV and retained the answer for the follow-up. |
| `pdf_input_url.py` | PASS | Encoded the simulated download as a PDF and retained the answer for the follow-up. |
| `structured_output.py` | PASS | LiteLLM received a JSON object format followed by the MovieScript schema. |
| `tool_use.py` | PASS | The local tool returned 24 in each mode. Each request included the tool result on the next call. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The demo interpreter loaded the provider adapter. The development interpreter used a stand-in for the missing SDK. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [audio_input_agent.py](audio_input_agent.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_bytes.py](pdf_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The request referenced the correct bundled file. The second turn included the previous answer. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** Validated JSON mode and structured output. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/litellm/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/litellm/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/litellm/memory.py` — The second prompt included the opening of the story. Both turns printed the stored conversation from InMemoryDb.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
