# Groq test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/groq/` with scripted model responses. External services were simulated.

**Result:**

- [compare_decimals.py](compare_decimals.py) DeepSeek ran before the Groq Qwen response.
- [fast_reasoning.py](fast_reasoning.py) Model calls in order — `openai/gpt-oss-120b`, `deepseek-v4-flash`, `qwen/qwen3.6-27b`.
- [gpt_oss.py](gpt_oss.py) Model calls in order — `openai/gpt-oss-120b`. Checked the provider request with a simulated transport.
- [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) Model calls in order — `openai/gpt-oss-120b`, `claude-sonnet-4-6`. Checked the provider request with a simulated transport.

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/02_models/groq/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [gpt_oss.py](gpt_oss.py) | GPT-OSS received medium effort and include_reasoning. The adapter returned the answer text. |
| [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) | Only GPT-OSS answer text passed to Claude. The separate Groq reasoning field stayed out of the Claude request. |

A simulated failure in the separate reasoning stage still allowed the answer model to respond. Check both stages when evaluating the result.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/groq/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [compare_decimals.py](compare_decimals.py) | Verified both model invocations and observed the final output. |
| [fast_reasoning.py](fast_reasoning.py) | Invoked all three models and printed both timings. An injected error raised RunStatusError. |
| [gpt_oss_plus_claude.py](gpt_oss_plus_claude.py) | Verified both model invocations and observed the final output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---

### compare_decimals.py

**Status:** PASS

**Description:** Live run after swapping the retired qwen/qwen3-32b for openai/gpt-oss-20b (Groq no longer serves the qwen model; confirmed against the models API).

**Result:** Reasoning streamed and the agent answered 9.9 > 9.11 correctly.

---

### deepseek_plus_claude.py

**Status:** PASS

**Description:** Live run with the same model swap; Groq gpt-oss-20b reasons, Claude responds.

**Result:** Clean run, correct answer.

---
