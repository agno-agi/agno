# Groq test log

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/models/groq/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [9_11_or_9_9.py](9_11_or_9_9.py) | Verified both model invocations and observed the final output. |
| [fast_reasoning.py](fast_reasoning.py) | Invoked all three models and printed both timings. An injected error raised RunStatusError. |
| [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) | Verified both model invocations and observed the final output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---

### 9_11_or_9_9.py

**Status:** PASS

**Description:** Live run after swapping the retired qwen/qwen3-32b for openai/gpt-oss-20b (Groq no longer serves the qwen model; confirmed against the models API).

**Result:** Reasoning streamed and the agent answered 9.9 > 9.11 correctly.

---

### deepseek_plus_claude.py

**Status:** PASS

**Description:** Live run with the same model swap; Groq gpt-oss-20b reasons, Claude responds.

**Result:** Clean run, correct answer.

---
