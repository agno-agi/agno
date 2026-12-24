# TEST_LOG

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
