# Azure openai test log

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/models/azure_openai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [foundry_responses.py](foundry_responses.py) | The deployment ID and medium effort with automatic summary reached /openai/v1/responses. Missing configuration stopped before any request. |
| [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) | The two Chat Completions calls used the configured reasoning and answer deployments. GPT-5.2 received medium effort. |

A simulated failure in the separate reasoning stage still allowed the answer model to respond. Check both stages when evaluating the result.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/models/azure_openai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [basic_reasoning_stream.py](basic_reasoning_stream.py) | Streamed the answer and reported the completed event's character count. |
| [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) | Verified both model invocations and observed the final output. |
| [reasoning_with_tools.py](reasoning_with_tools.py) | Observed streamed fixture output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
