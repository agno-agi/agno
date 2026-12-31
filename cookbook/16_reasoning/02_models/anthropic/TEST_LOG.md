# Anthropic test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/anthropic/` with scripted model responses. External services were simulated.

**Result:**

- [async_reasoning_stream.py](async_reasoning_stream.py) A completed stream with no summary printed zero. A partial answer without completion raised an error.
- [basic_reasoning.py](basic_reasoning.py) Model calls in order — `claude-sonnet-4-6`, `claude-sonnet-4-6`, `claude-sonnet-4-6`.
- [basic_reasoning_stream.py](basic_reasoning_stream.py) A completed stream with no summary printed zero. A partial answer without completion raised an error.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/anthropic/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [async_reasoning_stream.py](async_reasoning_stream.py) | Streamed the answer and reported the completed event's character count. |
| [basic_reasoning.py](basic_reasoning.py) | Both answers and a character count printed. Verified three model invocations. |
| [basic_reasoning_stream.py](basic_reasoning_stream.py) | Streamed the answer and reported the completed event's character count. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---

### basic_reasoning_stream.py

**Status:** PASS

**Description:** Streaming reasoning with a Claude reasoning model using extended thinking.

**Result:** Thinking and response panels stream and the answer is correct.

---
