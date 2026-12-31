# Agents test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/03_agents/` with scripted model responses. External services were simulated.

**Result:**

- [analyse_treaty_of_versailles.py](analyse_treaty_of_versailles.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [fibonacci.py](fibonacci.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [finance_agent.py](finance_agent.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [is_9_11_bigger_than_9_9.py](is_9_11_bigger_than_9_9.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [life_in_500000_years.py](life_in_500000_years.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [logical_puzzle.py](logical_puzzle.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [mathematical_proof.py](mathematical_proof.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [python_101_curriculum.py](python_101_curriculum.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [scientific_research.py](scientific_research.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [ship_of_theseus.py](ship_of_theseus.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.
- [strawberry.py](strawberry.py) Model calls in order — `gpt-6.1-terra`, `deepseek-v4-flash`, `gpt-6.1-terra`.
- [trolley_problem.py](trolley_problem.py) Model calls in order — `deepseek-v4-flash`, `gpt-6.1-terra`.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/03_agents/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [analyse_treaty_of_versailles.py](analyse_treaty_of_versailles.py) | Verified both model invocations and observed the final output. |
| [fibonacci.py](fibonacci.py) | Verified both model invocations and observed the final output. |
| [finance_agent.py](finance_agent.py) | Verified both model invocations and observed the final output. |
| [is_9_11_bigger_than_9_9.py](is_9_11_bigger_than_9_9.py) | Verified both model invocations and observed the final output. |
| [life_in_500000_years.py](life_in_500000_years.py) | Verified both model invocations and observed the final output. |
| [logical_puzzle.py](logical_puzzle.py) | Verified both model invocations and observed the final output. |
| [mathematical_proof.py](mathematical_proof.py) | Verified both model invocations and observed the final output. |
| [python_101_curriculum.py](python_101_curriculum.py) | Verified both model invocations and observed the final output. |
| [scientific_research.py](scientific_research.py) | Verified both model invocations and observed the final output. |
| [ship_of_theseus.py](ship_of_theseus.py) | Verified both model invocations and observed the final output. |
| [strawberry.py](strawberry.py) | Ran both async paths and printed the expected count. |
| [trolley_problem.py](trolley_problem.py) | Verified both model invocations and observed the final output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
