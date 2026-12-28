# TEST_LOG

## 2026-12-28 · Command-line options and tool use

**PASS** — Each script imported without credentials and printed `--help` with the provider module unavailable. Ran the examples in the development and demo interpreters using installed or locally cached provider SDKs. Blocked outbound connections and supplied scripted replies for model and search requests. No live provider checks.

- [basic.py](basic.py) printed a story with both model IDs in all four combinations of streaming and sync or async execution.
- [tool_use.py](tool_use.py) returned the Paris and Tokyo forecasts on both paths.
- [async_tool_use.py](async_tool_use.py) streamed the search summary with the default model and the Small override.
- [structured_output.py](structured_output.py) validated a movie pitch after a simulated search in sync and async modes.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. Initial tests used stand-ins for missing SDK imports. A second run used locally cached SDKs (Mistral 3.14.0 and 2.9.4). Each script serialized a request to the expected endpoint. The transport stopped before sending it. Agent responses were simulated.

| Script | Status | Observed offline |
| --- | --- | --- |
| [image_compare_agent.py](image_compare_agent.py) | PASS | Two placeholder diagrams were encoded as PNG data URLs in the expected order. |
| [mistral_small.py](mistral_small.py) | PASS | Verified a web search and a streamed reply using synthetic results. |
| [structured_output_with_tool_use.py](structured_output_with_tool_use.py) | PASS | A search returned a typed profile. Invalid fields and model errors stopped execution. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `mistral_small.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated sample scripts on both the sync and async paths. |
| `structured_output_with_tool_use.py` | PASS | Constructed the search agent and validated a sample person profile. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_bytes_input_agent.py` | PASS | Checked image bytes in the agent input. |
| `image_compare_agent.py` | PASS | Both local workflow diagram paths resolved. |
| `image_file_input_agent.py` | PASS | Checked image path in the agent input. |
| `image_ocr_with_structured_output.py` | PASS | Validated sample receipt data against the output schema. |
| `image_transcribe_document_agent.py` | PASS | Checked image path in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The optional SDK was unavailable. An adapter stand-in exercised the script and Agno run logic. The actual provider adapter remains unverified. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_bytes_input_agent.py](image_bytes_input_agent.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_file_input_agent.py](image_file_input_agent.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_ocr_with_structured_output.py](image_ocr_with_structured_output.py) | PASS (offline) | The typed receipt validated and the error case propagated. |
| [image_transcribe_document_agent.py](image_transcribe_document_agent.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** Validated synchronous and asynchronous calls. Incomplete fields and simulated failures on either request raised errors. No search was performed. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/mistral/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Session examples ran in both environments.

## 2026-12-24 · Provider guides

Development and demo environments both passed the imports and commands below with local responses, a temporary working directory and network access blocked. The command format is `python cookbook/90_models/mistral/FILE.py` with one option combination per run. Direct runs can incur charges. Both used a local cached copy of Mistral 3.14.0. Web results, memory updates and summaries used fixtures. The memory example used two fresh SQLite databases per environment. Credentials, live data, provider access and response quality remain unverified.

| Script | Modes checked | Status | Observed offline |
| --- | --- | --- | --- |
| [basic.py](basic.py) | default, `--stream`, `--async`, `--async --stream`, `--model mistral-large-latest`, `--stream --model mistral-large-latest`, `--async --model mistral-large-latest`, `--async --stream --model mistral-large-latest` | PASS | All four call modes sent one request each on both model IDs. |
| [tool_use.py](tool_use.py) | default, `--async` | PASS | Both sync and async calls passed the Paris and Tokyo forecasts back to the model. |
| [async_tool_use.py](async_tool_use.py) | default | PASS | The async stream requested a search and the second call included its result. |
| [structured_output.py](structured_output.py) | default, `--async`, `--async --model mistral-small-latest` | PASS | Synchronous and asynchronous Large and asynchronous Small returned a typed MovieScript after web search. |
| [structured_output_with_tool_use.py](structured_output_with_tool_use.py) | default | PASS | The search fixture reached the next request and the result parsed into a Person. |
| [memory.py](memory.py) | default | PASS | Two fresh databases preserved the sample memory and summary within each run. The dinner request included the stored preference. |
| [mistral_small.py](mistral_small.py) | default | PASS | The tool result was included in the next streaming request. |
| [image_bytes_input_agent.py](image_bytes_input_agent.py) | default | PASS | The request contained the bundled JPEG and the answer appeared in the terminal. |
| [image_file_input_agent.py](image_file_input_agent.py) | default | PASS | The request contained the bundled JPEG and the answer appeared in the terminal. |
| [image_ocr_with_structured_output.py](image_ocr_with_structured_output.py) | default | PASS | The bundled JPEG reached the request and the response parsed as a Receipt. |
| [image_transcribe_document_agent.py](image_transcribe_document_agent.py) | default | PASS | The request contained the bundled JPEG and the answer appeared in the terminal. |
| [image_compare_agent.py](image_compare_agent.py) | default | PASS | The request included two PNG data URLs. |
