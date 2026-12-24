# TEST_LOG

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
