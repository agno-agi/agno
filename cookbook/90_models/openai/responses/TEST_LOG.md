# TEST_LOG

## 2026-12-28 · First request, service tier and retry controls

**PASS** — [basic.py](basic.py) sent one request in each of four modes. [agent_flex_tier.py](agent_flex_tier.py) sent the selected Flex or default tier with buffered or streamed output and storage disabled. [retry.py](retry.py) stopped on a terminal error. [with_retries.py](with_retries.py) recovered from simulated temporary errors and stopped on exhaustion. Used intercepted requests in development and demo. No live service calls.

## 2026-12-24 — Native OpenAI guides

Offline checks used the development and demo environments. Each listed script imported without a key. Runs used temporary storage, real Agno and SDK request construction, and simulated provider transports. No live model, search, price or media service was called. File and media tests used inert placeholders. No media was generated or played.

Replay the corresponding commands from the repository root with `python cookbook/90_models/openai/responses/<script>`. Use the flags in the [guide](README.md) to compare input and streaming modes. Live runs require credentials and may cost money.

| Script | Status | Observation |
| --- | --- | --- |
| [agent_flex_tier.py](agent_flex_tier.py) | PASS | A streamed request included `service_tier="flex"` and the configured tier-specific model. |
| [background.py](background.py) | PASS | A queued submission requested storage. The next SDK call retrieved the completed report by ID. A simulated failed submission raised before polling. |
| [basic.py](basic.py) | PASS | All four flag combinations made one Responses request each. The transport matched sync or async and streaming options. Each request disabled response storage. |
| [basic_stream_metrics.py](basic_stream_metrics.py) | PASS | The saved streamed run reported 10 input, four output and 14 total fixture tokens. |
| [db.py](db.py) | PASS | The second prompt included the first workshop turn. Temporary SQLite stored two runs. |
| [deep_research_agent.py](deep_research_agent.py) | PASS | Both paths allowed one built-in tool call. The default sent `web_search`. A simulated deep-research model received `web_search_preview` automatically. Both a returned source and the no-citation branch were displayed. |
| [file_input_direct.py](file_input_direct.py) | PASS | CSV bytes, a public PDF URL and a supplied local PDF path each produced one input file. Missing files and conflicting options stopped before transport. |
| [image_agent.py](image_agent.py) | PASS | The receipt path resolved and its placeholder became a JPEG data URL. |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS | The supplied bytes and explicit MIME type produced the expected JPEG data URL. |
| [image_agent_file.py](image_agent_file.py) | PASS | Inferred and explicit MIME types produced matching request inputs. |
| [image_agent_with_memory.py](image_agent_with_memory.py) | PASS | Only the first request included the receipt. The follow-up used the prior response ID. |
| [image_generation_agent.py](image_generation_agent.py) | PASS | The required tool call passed the model ID to a simulated endpoint. Inert bytes reached an in-memory file. Missing output raised an error. |
| [knowledge.py](knowledge.py) | PASS with extra demo dependencies | Temporary LanceDB returned the cooking time and serving details using fixed embeddings. Dev passed. Demo imported the script but lacked LanceDB. A separate demo run with development dependencies added to the module search path passed. |
| [memory.py](memory.py) | PASS | A simulated memory reached the second session. The first summary and saved preference printed from temporary SQLite. |
| [metrics.py](metrics.py) | PASS | A real local seat-count tool returned 14. Two fixture requests reported 14 tokens each and 28 in total. |
| [pdf_input_local.py](pdf_input_local.py) | PASS | The initial input included the PDF filename and placeholder bytes. The follow-up referenced its response ID. |
| [pdf_input_url.py](pdf_input_url.py) | PASS | The request included the public PDF URL and built-in web search. Both the source and no-citation cases printed. |
| [reasoning_effort.py](reasoning_effort.py) | PASS | The streamed request included `xhigh` effort and an automatic summary. |
| [reasoning_gpt_5_6_sol.py](reasoning_gpt_5_6_sol.py) | PASS | The Sol request advertised the price tool. The simulated NVDA quote appeared in the follow-up. |
| [stored_responses_without_chaining.py](stored_responses_without_chaining.py) | PASS | Both requests sent `store=True`. The second contained the initial project name and assistant text without `previous_response_id`. |
| [structured_output.py](structured_output.py) | PASS | Three typed movie pitches validated. The requests used JSON mode, strict schema and relaxed schema in order. |
| [structured_output_with_tools.py](structured_output_with_tools.py) | PASS | A simulated DDGS result reached the second request and the response validated as a movie script. |
| [tool_use.py](tool_use.py) | PASS | The four flag combinations each executed `search_news` against simulated DDGS results and passed the headline to the follow-up request. |
| [tool_use_gpt_5.py](tool_use_gpt_5.py) | PASS | The GPT-5 follow-up carried a simulated TSLA quote after the price tool ran. |
| [tool_use_o3.py](tool_use_o3.py) | PASS | The o3 request included the price tool. Its result reached the next request. |
| [verbosity_control.py](verbosity_control.py) | PASS | The same question was sent once at low verbosity and once at high verbosity. |
| [websearch_builtin_tool.py](websearch_builtin_tool.py) | PASS | The built-in search and save tools were available. A real temporary report contained the fixture text. A missing report raised an error. |
| [zdr_reasoning_agent.py](zdr_reasoning_agent.py) | PASS | All three turns requested encrypted reasoning and sent `store=False` without a previous response ID. The last input included both earlier turns. |

## Earlier checks

### stored_responses_without_chaining.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` using the real Agent and
OpenAI SDK with a mocked HTTP transport. The example performs a regular first
turn and a streaming follow-up in the same in-memory session.

**Result:** Both requests sent `store=True` and omitted `previous_response_id`.
The follow-up included the current instructions and the previous user/assistant
exchange. Live provider execution was not run because `OPENAI_API_KEY` was not
configured. Separate unit tests cover sync/async request construction and
encrypted reasoning plus tool-call replay.

---

### reasoning_effort.py

**Status:** PASS

**Description:** Runs `OpenAIResponses(id="gpt-5.5", reasoning_effort="xhigh", reasoning_summary="auto")` against the live API and asks the three-switches riddle.

**Result:** The API accepted `xhigh`, the run streamed a thinking summary for 4.0s and answered the riddle correctly.

---

### agent_flex_tier.py

**Status:** PASS

**Description:** Moved off `o4-mini`, which OpenAI shut down on 2026-10-23 (404), to `gpt-5.6-terra`. Runs `OpenAIResponses(id="gpt-5.6-terra", service_tier="flex")` against the live API.

**Result:** The flex tier request is accepted and the two-sentence story prints.

---

### zdr_reasoning_agent.py

**Status:** PASS

**Description:** Moved off `o4-mini` to `gpt-5.6-terra`. Runs three turns with `store=False`, `reasoning_summary="auto"` and history from `InMemoryDb`.

**Result:** All three turns answer and the follow-ups resolve "that country" from history.

---

### reasoning_gpt_5_6_sol.py

**Status:** PASS

**Description:** Renamed from `reasoning_o3_mini.py`: `o3-mini` was shut down on 2026-10-23, and the example now runs its listed replacement, `gpt-5.6-sol`.

**Result:** The agent calls `get_current_stock_price` and prints the NVDA report.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `agent_flex_tier.py` | PASS | Captured one prompt with the configured model. |
| `deep_research_agent.py` | PASS | Captured one prompt with the configured model. |
| `reasoning_effort.py` | PASS | Captured one prompt with the configured model. |
| `reasoning_gpt_5_6_sol.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Built JSON, strict and guided request formats. All three validated a sample script. |
| `structured_output_with_tools.py` | PASS | Validated a sample movie script against the output schema. |
| `tool_use_gpt_5.py` | PASS | Captured one prompt with the configured model. |
| `tool_use_o3.py` | PASS | Captured one prompt with the configured model. |
| `websearch_builtin_tool.py` | PASS | Verified that the file toolkit exposed only the save function in a temporary folder. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |
| `pdf_input_url.py` | PASS | The stored run returned a sample web citation. No PDF or web fetch ran. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent.py` | PASS | Checked image path in the agent input. |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_agent_with_memory.py` | PASS | Checked image path in the agent input. The follow-up included the first answer. |
| `image_generation_agent.py` | PASS | Intercepted a file write with sample bytes. Empty responses raised an error. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. The follow-up included the first answer. |

## 2026-12-24 · Import and provider checks

[Offline checks](../../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_file.py` | PASS | Both MIME settings produced identical JPEG data in the two requests. No file was downloaded or saved. |
| `zdr_reasoning_agent.py` | PASS | All three requests used store=False and requested encrypted reasoning. The last request included conversation history and omitted the previous response ID. |

## 2026-12-24 · Verbosity and token usage

**Offline** · Ran the [three examples](README.md#verbosity-and-token-usage) with the OpenAI SDK and simulated HTTP responses. Imports made no requests. A separate HTTP 400 on each first request stopped the example. No live model was tested.

| Script | Status | Observed offline |
| --- | --- | --- |
| `verbosity_control.py` | PASS | Sent identical input with low and high verbosity in the Responses text options. |
| `basic_stream_metrics.py` | PASS | The streamed answer was saved with 11 input, seven output and 18 total tokens. |
| `metrics.py` | PASS | The local tool returned 14. Each model response reported 18 tokens and the run reported 36. |

## 2026-12-24 · Offline request and output checks

The development and demo interpreters imported each module in an empty folder. Entry points ran with network access blocked and scripted provider responses. Real OpenAI SDK requests were intercepted at the HTTP transport. Media contents and output files were replaced with placeholders. No external services, actual media or playback were used. Provider availability, prices and live results remain unverified.

| Example | Status | Observed |
| --- | --- | --- |
| [agent_flex_tier.py](agent_flex_tier.py) | PASS (offline) | The streaming request specified the Flex tier. |
| [db.py](db.py) | PASS (offline) | Two runs persisted in temporary SQLite and the second request included the workshop location. |
| [deep_research_agent.py](deep_research_agent.py) | PASS (offline) | A Responses request carried web_search and max_tool_calls=1. The script displayed the returned source link. |
| [image_agent.py](image_agent.py) | PASS (offline) | The sample path resolved and the request included a JPEG data URL. |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | The request encoded the substituted bytes with the JPEG MIME type. |
| [image_agent_file.py](image_agent_file.py) | PASS (offline) | Both MIME settings produced the same image input in two requests. |
| [image_agent_with_memory.py](image_agent_with_memory.py) | PASS (offline) | The follow-up referred to the prior response without attaching another image. |
| [image_generation_agent.py](image_generation_agent.py) | PASS (offline) | The agent required a single image tool call and passed placeholder bytes to an in-memory file. A missing image raised an error. |
| [knowledge.py](knowledge.py) | PASS (offline) | The development environment inserted and retrieved the recipe in temporary LanceDB with fixed embeddings. The prompt included the cooking time. The demo environment lacks LanceDB and passed import only. |
| [memory.py](memory.py) | PASS (offline) | A simulated memory entered the second session. The script printed the lunch summary and stored preference. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The first request included the filename and placeholder bytes. The follow-up referenced the prior response. |
| [pdf_input_url.py](pdf_input_url.py) | PASS (offline) | The request passed a URL and a search tool. Both a returned citation and missing citations were handled. |
| [reasoning_effort.py](reasoning_effort.py) | PASS (offline) | The streaming request specified xhigh effort and an automatic reasoning summary. |
| [structured_output.py](structured_output.py) | PASS (offline) | Three typed pitches validated for JSON mode, strict schema and guided schema. |
| [structured_output_with_tools.py](structured_output_with_tools.py) | PASS (offline) | A simulated search fed a typed pitch. Only the web search function was available. |
| [tool_use_gpt_5.py](tool_use_gpt_5.py) | PASS (offline) | The request selected GPT-5 and passed the simulated TSLA price to the model. |
| [tool_use_o3.py](tool_use_o3.py) | PASS (offline) | The request selected o3 and passed the simulated TSLA price to the model. |
| [websearch_builtin_tool.py](websearch_builtin_tool.py) | PASS (offline) | Only web search and save_file were available. The file tool wrote a nonempty temporary report. A missing file raised an error. |
| [zdr_reasoning_agent.py](zdr_reasoning_agent.py) | PASS (offline) | Three requests sent store=False and requested encrypted reasoning. The final input carried the full exchange without a prior response ID. |

### metrics.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare message and run totals after one tool call.

**Result:** Two simulated responses reported 18 tokens each. The run total was 36. Verified with the development and demo interpreters with external connections blocked.

---

### pdf_file_search.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Tested `python cookbook/90_models/openai/responses/pdf_file_search.py --index-pdf demo.pdf` and `--index-sample` in development and demo. Used temporary state, inert inputs and intercepted SDK requests. Imports, missing options and conflicting inputs made no calls.

**Result:** Each interpreter passed 51 scenarios plus input checks. Both questions used one file and one store. Checked expiry settings, timeouts, lost creation responses, index mismatch, failed and cancelled indexing, rejected requests and unconfirmed deletions. Each known resource received a separate cleanup attempt. Combined failures reported the leftover IDs and preserved the original error. No live file search, downloads or uploads.

---
