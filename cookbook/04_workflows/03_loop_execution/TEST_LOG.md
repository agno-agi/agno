# Loop workflow checks

## 28 December 2026 · Local replay

**PASS** · Checked all three loops, including the accumulated score and a control with output forwarding disabled.

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked.

### [loop_iterative_accumulation.py](loop_iterative_accumulation.py)

**PASS** The loop forwarded 45 to the next iteration and stopped at 55.

---

## Earlier checks

## 24 December 2026

**Status** PASS for isolated execution in both the development and demo environments.

Imported each script without credentials, then ran each default example twice per environment. Used real Agno workflows, the OpenAI SDK with local Responses fixtures, and simulated search results. The checks inspected tool results, the messages passed between steps and the final output. A synchronization barrier verified overlapping requests in the parallel examples. No provider was contacted. Live search quality, answer accuracy and cost remain unverified.

| Script | Observed behavior |
| --- | --- |
| [loop_iterative_accumulation.py](loop_iterative_accumulation.py) | The real Python executor advanced 35 to 45 to 55 without model or tool fixtures. Inputs 40, 0 and −100 exercised one pass, five async passes and the ten-pass cap. |
| [loop_basic.py](loop_basic.py) | Duplicate links prompted another pass. A second distinct URL stopped the loop. Verified one pass, two passes, a three-pass cap and async execution. The writer received the last notes. |
| [loop_with_parallel.py](loop_with_parallel.py) | The two source requests overlapped on each default pass. Both results reached the analyst. The SDK requested the `Analysis` schema. Verified immediate readiness, readiness on the second pass, three unsuccessful passes and async execution. The writer received the final flag and notes. |

Run the examples manually using the [folder instructions](README.md). These static checks also passed from the repository root.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/04_workflows/03_loop_execution
ruff check cookbook/04_workflows/03_loop_execution
ruff check --select I cookbook/04_workflows/03_loop_execution
ruff format --check cookbook/04_workflows/03_loop_execution
```

## Earlier results

On 8 February 2026 both research examples timed out after 35 seconds. The earlier log had no result for the accumulation example.

### loop_iterative_accumulation.py

**Status:** PASS (local, 2026-12-25)

**Description:** Forward the score across loop iterations.

**Result:** The loop printed 35 to 45 and 45 to 55, then stopped. Verified with the development and demo interpreters with external connections blocked.

---
