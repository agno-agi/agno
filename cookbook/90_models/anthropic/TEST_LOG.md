# TEST_LOG

## 28 December 2026 · Setup guide attachments

**PASS** csv_input.py and markdown_input.py loaded the moved sample paths in both interpreters. Intercepted the response printer and verified the attached file bytes without sending a request.

## 2026-12-28 · [advisor.py](advisor.py)

**PASS** — Verified the advisor beta header and the Opus advisor definition on a Sonnet request. The fixture supplied a final answer without invoking an advisor. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. No hosted tool executed. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [advisor.py](advisor.py) | PASS | `claude-sonnet-4-6` | The request set the advisor beta header and included `claude-opus-4-6` as the advisor tool. Printed the simulated reply. No live advisor invocation was tested. |
| [adaptive_thinking.py](adaptive_thinking.py) | PASS | `claude-sonnet-4-6` | Both modes requested adaptive thinking, high effort and 4,096 output tokens. |
| [append_trailing_user_message.py](append_trailing_user_message.py) | PASS | `claude-opus-4-7` | Opus used adaptive thinking. Sonnet received the assistant turn and the default or custom user continuation. A refused final request surfaced. |
| [pydantic_tool_input.py](pydantic_tool_input.py) | PASS | `claude-sonnet-4-6` | Ran both fulfillment branches, sync and async. The local tool returned 825 cents in all four cases. A skipped tool and a refused request surfaced. |
| [server_tools_multi_turn.py](server_tools_multi_turn.py) | PASS | `claude-sonnet-4-6` | Three turns declared search, fetch and code execution. The simulated hosted search block survived into both follow-ups. A refused first request stopped the run. |
| [thinking.py](thinking.py) | PASS | `claude-sonnet-4-5` | Both modes sent a 1,024-token thinking budget and a 2,048-token output limit. |

---

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/90_models/anthropic/basic.py`. Check the model FAQ example in both environments with simulated responses.

**Result:** The explicit Claude model received the question and returned a sample story.

---

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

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
- `knowledge.py` retrieved the cooking time and rice pairing from a real
  temporary LanceDB index with fixture vectors. The demo run loaded LanceDB
  from the development environment.
- `structured_output.py` accepted a typed movie and rejected invalid and
  failed replies. `structured_output_stream.py` printed the Kyoto plan after
  one buffered provider request. `structured_output_strict_tools.py` sent a
  strict weather tool, called it and validated the temperature.
- `betas.py` and `context_management.py` sent the context editing beta and
  matching request settings. Each ran three local lookups. The context
  example showed both a reported edit and the absence of edits.
- `code_execution.py` requested the hosted execution tool. No code ran on
  the service. `prompt_caching.py` reused the system prefix and displayed
  simulated write and read counters.
- `image_input_url.py` and `image_input_bytes.py` produced image blocks.
  `pdf_input_local.py` and `pdf_input_bytes.py` encoded PDF bytes.
  `pdf_input_url.py` supplied a URL. All file payloads were fixtures.

Intercepted HTTP requests from Anthropic SDK 2.25.0 in development and 1.2.0 in demo.

### thinking.py

**Status:** PASS

**Description:** Extended thinking with sync and streaming responses. Model id bumped from the retired claude-3-7-sonnet-20250219 to claude-sonnet-4-5.

**Result:** Both runs return a thinking block followed by the response.

---

### adaptive_thinking.py

**Status:** PASS

**Description:** Adaptive thinking with output_config effort on claude-sonnet-4-6.

**Result:** Response streams with thinking and a full markdown answer.

---

### financial_analyst_thinking.py

**Status:** PASS

**Description:** Interleaved thinking with calculator and yfinance tools, streaming. Exercises replay of stored thinking blocks alongside tool_use blocks inside a single tool-use turn. Model id bumped from the retired claude-sonnet-4-20250514 to claude-sonnet-4-5.

**Result:** Thinking, tool calls and the final response complete. A transient TLS read error on one request was retried by the Anthropic SDK and did not affect the run.

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_with_timeout.py` | PASS | Captured one prompt with the configured model. |
| `code_execution.py` | PASS | Captured one prompt with the configured model. |
| `financial_analyst_thinking.py` | PASS | Captured one prompt with the configured model. |
| `mcp_connector.py` | PASS | Captured one prompt with the configured model. |
| `structured_output_strict_tools.py` | PASS | Constructed a strict tool and validated a sample weather response. |
| `web_fetch.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `csv_input.py` | PASS | Built the request from the sample travel expense CSV. |
| `image_input_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_input_file_upload.py` | PASS | Checked file ID in the request and cleanup after success or error. |
| `image_input_local_file.py` | PASS | Checked image path in the agent input. |
| `image_input_url.py` | PASS | Checked image URL in the agent input. |
| `pdf_input_bytes.py` | PASS | Checked PDF bytes in the agent input. |
| `pdf_input_file_upload.py` | PASS | Checked file ID in the request and cleanup after success or error. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. |
| `pdf_input_url.py` | PASS | Checked PDF URL in the agent input. |
| `prompt_caching.py` | PASS | Checked shared system text, cache settings and two prompts. |
| `prompt_caching_extended.py` | PASS | Checked shared system text, cache settings and two prompts. |

### 2026-12-24 · `markdown_input.py`

**PASS** for [offline execution checks](../TEST_LOG.md#2026-12-24--import-safety-and-reruns). No requests on import. Claude’s message formatter received both meeting and train times from a Markdown attachment. The example read the existing itinerary and wrote no notes file. A simulated model failure left no output. Live requests remain unverified.

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `context_management.py` | PASS | Three local seat lookups ran. Checked both simulated edit counts and the no-edits message. |
| `prompt_caching_multi_block.py` | PASS | Verified the default five-minute tool and system blocks and the alternate one-hour system blocks. Ran the local calculator. |
| `prompt_caching_with_dynamic_block.py` | PASS | The cached prefix stayed identical while the uncached timestamp changed. |
| `web_search.py` | PASS | Checked the built-in search request, simulated usage count and missing metrics fallback. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_input_bytes.py](image_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [image_input_file_upload.py](image_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. |
| [image_input_local_file.py](image_input_local_file.py) | PASS (offline) | The request referenced the correct bundled file. |
| [pdf_input_bytes.py](pdf_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. A model failure propagated. |
| [pdf_input_file_upload.py](pdf_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The request referenced the correct bundled file. A model failure propagated. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/anthropic/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/anthropic/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/anthropic/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Provider requests and tools

**Status:** PASS offline. Imported without credentials and ran each example twice in development and demo. Provider SDK requests used a local test transport with simulated responses. Network access was blocked. Live provider access, tool availability and answer quality remain unverified. External data used fixtures.

- `python cookbook/90_models/anthropic/basic_with_timeout.py` — Captured the default 15-second timeout. A simulated one-second timeout made one request and raised a run error. Zero seconds failed before any request.
- `python cookbook/90_models/anthropic/code_execution.py` — Captured the hosted execution tool and matching beta header. No remote code ran.
- `python cookbook/90_models/anthropic/context_management.py` — Ran all three local seat lookups. Simulated context edits printed two cleared results and eleven tokens. The no-edit case also printed an explanation.
- `python cookbook/90_models/anthropic/csv_input.py` — The Claude request included the local receipts CSV as a plain-text document.
- `python cookbook/90_models/anthropic/financial_analyst_thinking.py` — Verified the thinking budget and interleaving header. Two fixture quotes and the real calculator result reached the next request.
- `python cookbook/90_models/anthropic/image_input_url.py` — Stubbed the image download with inert bytes. The adapter sent a base64 JPEG content block to the test transport.
- `python cookbook/90_models/anthropic/markdown_input.py` — The Claude request included the exact workshop itinerary as a plain-text document.
- `python cookbook/90_models/anthropic/mcp_connector.py` — The MCP toolset matched the DeepWiki server name and connector beta header. No server was contacted.
- `python cookbook/90_models/anthropic/pdf_input_url.py` — The adapter preserved the public PDF URL in a document block without downloading it.
- `python cookbook/90_models/anthropic/prompt_caching.py` — Both requests used the same cacheable system block. Simulated cache writes and reads reached the output.
- `python cookbook/90_models/anthropic/prompt_caching_extended.py` — Both requests used the same system prefix with a one-hour TTL. The fixture reported separate cache reads and writes.
- `python cookbook/90_models/anthropic/prompt_caching_multi_block.py` — Verified separate tool and system breakpoints, an uncached preference and the local calculator result. The one-hour variation removed the separate tool breakpoint.
- `python cookbook/90_models/anthropic/prompt_caching_with_dynamic_block.py` — The stable prefix stayed identical. The uncached UTC timestamp changed between requests.
- `python cookbook/90_models/anthropic/structured_output_strict_tools.py` — Captured a strict tool with required city and unit, exercised the local tool and parsed the typed answer at 22 degrees Celsius.
- `python cookbook/90_models/anthropic/web_fetch.py` — Captured the hosted web fetch tool with a one-use limit.
- `python cookbook/90_models/anthropic/web_search.py` — Captured a python.org search restriction. Both a reported search count and missing usage were handled.
