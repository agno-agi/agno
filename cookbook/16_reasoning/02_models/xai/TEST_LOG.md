# Xai test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/xai/` with scripted model responses. External services were simulated.

**Result:**

- [reasoning_effort.py](reasoning_effort.py) Model calls in order — `grok-3-mini-fast`. Checked the provider request with a simulated transport.

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/02_models/xai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [reasoning_effort.py](reasoning_effort.py) | The xAI Chat Completions request included high effort, company information and price tools. The model returned a streamed answer. |

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/xai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [reasoning_effort.py](reasoning_effort.py) | Observed streamed fixture output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
