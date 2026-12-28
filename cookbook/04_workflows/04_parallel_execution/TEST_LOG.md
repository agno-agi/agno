# Parallel workflow checks

## 28 December 2026 · Local replay

**PASS** · Exercised the four parallel workflows with local steps or simulated provider responses.

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked.

### [parallel_delivery.py](parallel_delivery.py)

**PASS** Local won at 2 kg, Express at 6 kg. An incomplete pair of quotes raised an error.

### [plan_dispatch.py](plan_dispatch.py)

**PASS** Three orders produced the expected route and label. Thirteen items exceeded the loop limit and stopped before routing.

---

## Earlier checks

## 24 December 2026

**Status** PASS for isolated execution in both the development and demo environments.

Imported each script without credentials, then ran each default example twice per environment. Used real Agno workflows, the OpenAI SDK with local Responses fixtures, and simulated search results. The checks inspected tool results, the messages passed between steps and the final output. A synchronization barrier verified overlapping requests in the parallel examples. No provider was contacted. Live search quality, answer accuracy and cost remain unverified.

| Script | Observed behavior |
| --- | --- |
| [parallel_basic.py](parallel_basic.py) | Hacker News and web search overlapped. The writer received both results. The reviewer received the draft. An additional async run returned the review. |
| [parallel_with_condition.py](parallel_with_condition.py) | The default launched both searches concurrently, passed both results to Exa and sent its notes to analysis. Additional runs covered research without analysis, supplied AI notes without search, and supplied notes sent directly to the writer. |

Run the examples manually using the [folder instructions](README.md). These static checks also passed from the repository root.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/04_workflows/04_parallel_execution
ruff check cookbook/04_workflows/04_parallel_execution
ruff check --select I cookbook/04_workflows/04_parallel_execution
ruff format --check cookbook/04_workflows/04_parallel_execution
```

## Earlier results

On 8 February 2026 `parallel_basic.py` timed out after 35 seconds and `parallel_with_condition.py` failed because `exa_py` was missing.
