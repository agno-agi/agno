# Ollama test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/ollama/` with scripted model responses. External services were simulated.

**Result:**

- [local_reasoning.py](local_reasoning.py) Model calls in order — `qwq:32b`, `deepseek-r1:8b`.
- [reasoning_model_deepseek.py](reasoning_model_deepseek.py) Model calls in order — `deepseek-r1:14b`, `llama3.2:latest`. Checked the provider request with a simulated transport.

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/02_models/ollama/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [reasoning_model_deepseek.py](reasoning_model_deepseek.py) | DeepSeek R1 received a 4,096-token prediction limit. Llama 3.2 received the first answer. Both used localhost without authorization headers. |

A simulated failure in the separate reasoning stage still allowed the answer model to respond. Check both stages when evaluating the result.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/ollama/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [local_reasoning.py](local_reasoning.py) | Import passed. Execution skipped without `ollama`. |
| [reasoning_model_deepseek.py](reasoning_model_deepseek.py) | Import passed. Execution skipped without `ollama`. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
