# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_with_timeout.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Exercised sync and streaming calls with typed sample output. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_input_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_input_url.py` | PASS | Checked image URL in the agent input. |
| `pdf_input_bytes.py` | PASS | Checked PDF bytes in the agent input. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. |
| `prompt_caching.py` | PASS | Checked shared system text, cache settings and two prompts. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_input_bytes.py](image_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_bytes.py](pdf_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** Validated a synchronous answer and a stream of run events. Incomplete fields and simulated failures on either request raised errors. Agno waited for the whole answer before parsing it. Live model access and provider behavior remain unverified.
