# Conditional workflow checks

## 28 December 2026 · Local replay

**PASS** · Exercised all five condition examples with local decisions and intercepted search and model calls.

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked.

### [conditional_delivery.py](conditional_delivery.py)

**PASS** Pickup required a signature and delivery did not.

---

## Earlier checks

## 24 December 2026

**Status** PASS for isolated execution in both the development and demo environments.

Imported each script without credentials, then ran each default example twice per environment. Used real Agno workflows, the OpenAI SDK with local Responses fixtures, and simulated search results. The checks inspected tool results, the messages passed between steps and the final output. A synchronization barrier verified overlapping requests in the parallel examples. No provider was contacted. Live search quality, answer accuracy and cost remain unverified.

| Script | Observed behavior |
| --- | --- |
| [condition_basic.py](condition_basic.py) | A summary with 105 qubits triggered a second search. Without a measurement, the writer received the unchanged summary. |
| [condition_with_else.py](condition_with_else.py) | Both requests used the same workflow. Troubleshooting followed diagnosis only for technical issues. Both answers reached the follow-up step. Additional general and async technical requests passed. |
| [condition_with_list.py](condition_with_list.py) | The default ran the headline lookup alongside the three-step investigation. Individual branches and neither branch were also exercised. The writer saw the review and headline outputs when both ran. |
| [condition_with_parallel.py](condition_with_parallel.py) | All three source requests overlapped. Each individual source and a no-source request exercised the selection rules. The editor received the chosen results and passed its output to the writer. |

Run the examples manually using the [folder instructions](README.md). These static checks also passed from the repository root.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/04_workflows/02_conditional_execution
ruff check cookbook/04_workflows/02_conditional_execution
ruff check --select I cookbook/04_workflows/02_conditional_execution
ruff format --check cookbook/04_workflows/02_conditional_execution
```

## Earlier results

The 8 February 2026 runs of `condition_basic.py` and `condition_with_else.py` timed out after 35 seconds. The other two scripts failed because `exa_py` was missing.

### conditional_delivery.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare pickup and delivery at two order values.

**Result:** Only the higher-value pickup required a signature. The second order printed the delivery estimate. Verified with the development and demo interpreters with external connections blocked.

---
