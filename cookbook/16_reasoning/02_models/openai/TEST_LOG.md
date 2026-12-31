# Openai test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/02_models/openai/` with scripted model responses. External services were simulated.

**Result:**

- [gpt_5_6_sol.py](gpt_5_6_sol.py) Model calls in order — `gpt-5.6-sol`.
- [gpt_5_6_sol_with_tools.py](gpt_5_6_sol_with_tools.py) Model calls in order — `gpt-5.6-sol`.
- [gpt_5_mini.py](gpt_5_mini.py) Model calls in order — `gpt-5-mini`. Checked the provider request with a simulated transport.
- [gpt_5_mini_with_tools.py](gpt_5_mini_with_tools.py) Model calls in order — `gpt-5-mini`. Checked the provider request with a simulated transport.
- [gpt_6.py](gpt_6.py) Model calls in order — `gpt-6-astra`.
- [reasoning_effort.py](reasoning_effort.py) Model calls in order — `gpt-5.6-sol`.
- [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) Model calls in order — `gpt-6.1-terra`, `gpt-4.1`. Checked the provider request with a simulated transport.
- [reasoning_stream.py](reasoning_stream.py) A completed stream with no summary printed zero. A partial answer without completion raised an error.
- [reasoning_summary.py](reasoning_summary.py) Model calls in order — `gpt-6.1-terra`. Checked the provider request with a simulated transport.

## 25 December 2026 · Model and reasoning guides

Both environments used temporary state and simulated provider responses. Live model access and external data remain unverified.

### gpt_5_mini_with_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/16_reasoning/02_models/openai/gpt_5_mini_with_tools.py`. Compare a news summary with `--high-effort`.

**Result:** Each run retrieved five sample stories. Only the second requested high effort. Both sent the headlines into a follow-up request.

---

## 2026-12-24 · SDK request checks

**PASS** in both development and demo environments with temporary state. Each import ran with credentials unset. HTTP fixtures intercepted SDK requests. No live model, search, pricing or account access was tested.

From the repository root, run `.venvs/demo/bin/python cookbook/16_reasoning/02_models/openai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [gpt_5_mini.py](gpt_5_mini.py) | GPT-5 mini sent one Responses request with no tools. A simulated HTTP 400 returned no answer. |
| [gpt_5_mini_with_tools.py](gpt_5_mini_with_tools.py) | The tool retrieved five simulated stories and returned them to the model. Verified both the default and `--high-effort` request bodies. |
| [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) | GPT-6.1 Terra received medium effort and automatic summary. Both streamed summary and answer text reached GPT-4.1. |
| [reasoning_summary.py](reasoning_summary.py) | The Responses request asked for an automatic summary and registered web search without news search. |

A simulated failure in the separate reasoning stage still allowed the answer model to respond. Check both stages when evaluating the result.

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/02_models/openai/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [gpt_5_6_sol.py](gpt_5_6_sol.py) | Observed streamed fixture output. |
| [gpt_5_6_sol_with_tools.py](gpt_5_6_sol_with_tools.py) | Observed streamed fixture output. |
| [gpt_6.py](gpt_6.py) | Observed streamed fixture output. |
| [reasoning_effort.py](reasoning_effort.py) | Observed streamed fixture output. |
| [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) | Verified both model invocations and observed the final output. |
| [reasoning_stream.py](reasoning_stream.py) | Streamed content and reported a character count. An injected error raised RuntimeError. |
| [reasoning_summary.py](reasoning_summary.py) | Observed streamed fixture output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### gpt_6.py

**Status:** PASS (static validation only)

**Description:** Validated `cookbook/16_reasoning/02_models/openai/gpt_6.py` with
Ruff lint and format checks, Python parsing and compilation, and an import smoke
check using the development environment.

**Result:** All checks passed. Importing the example does not issue an API request.
Live GPT-6 execution was not tested.

---

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---

### reasoning_summary.py

**Status:** PASS

**Description:** Moved off `o4-mini`, which OpenAI shut down on 2026-10-23 (404), to `gpt-5.6-terra`. Runs with `reasoning_summary="auto"` and `WebSearchTools`.

**Result:** The reasoning summary and the NVDA/TSLA comparison table print. Some DuckDuckGo searches returned "No results found"; the run still completes.

---

### reasoning_effort.py

**Status:** PASS

**Description:** Moved off `o3-mini` to `OpenAIResponses(id="gpt-5.6-sol", reasoning_effort="high")`, since `OpenAIChat` rejects function tools for this model.

**Result:** The agent calls `web_search` and prints the report.

---

### reasoning_stream.py

**Status:** PASS

**Description:** Moved the reasoning model off `o3-mini`, which OpenAI shut down on 2026-10-23 (404), to its listed replacement `gpt-5.6-sol`.

**Result:** Reasoning events stream and the final answer prints.

---

### gpt_5_6_sol.py

**Status:** PASS

**Description:** Renamed from `o3_mini.py`: `o3-mini` was shut down on 2026-10-23, and the example now runs its listed replacement, `OpenAIResponses(id="gpt-5.6-sol")`.

**Result:** The trolley-problem answer prints.

---

### gpt_5_6_sol_with_tools.py

**Status:** PASS

**Description:** Renamed from `o3_mini_with_tools.py` and moved to `OpenAIResponses(id="gpt-5.6-sol")`. `OpenAIChat` rejects function tools for this model (`use /v1/responses or set reasoning_effort to 'none'`).

**Result:** The agent calls `web_search` and prints the report.

---
