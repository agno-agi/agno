# Deepseek test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/deepseek/` with scripted model responses. External services were simulated.

**Result:**

- [ethical_dilemma.py](ethical_dilemma.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`. Checked the provider request with a simulated transport.
- [plan_itinerary.py](plan_itinerary.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/02_models/deepseek/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [ethical_dilemma.py](ethical_dilemma.py) | The first call used DeepSeek V4 Flash. Its simulated reasoning text reached GPT-6.1 Terra on the Responses endpoint. |

A simulated failure in the separate reasoning stage still allowed the answer model to respond. Check both stages when evaluating the result.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/deepseek/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [ethical_dilemma.py](ethical_dilemma.py) | Verified both model invocations and observed the final output. |
| [plan_itinerary.py](plan_itinerary.py) | Verified both model invocations and observed the final output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
