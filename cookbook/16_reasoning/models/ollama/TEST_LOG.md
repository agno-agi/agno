# Ollama test log

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/models/ollama/<file>` after checking [setup and costs](README.md).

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
