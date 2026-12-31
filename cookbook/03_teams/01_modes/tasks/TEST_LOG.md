# Track work in tasks mode checks

## 27 December 2026 · Local checks

Replayed all 13 examples in this folder twice with temporary data and simulated responses. All passed offline. See individual results below.

### plan_and_test.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/01_modes/tasks/plan_and_test.py` from the repository root.

**Result:** QA received the 30-second limit and the completed engineering task. The team saw the 31-second test result.

---

### live_task_list.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/01_modes/tasks/live_task_list.py` from the repository root.

**Result:** The live status changes and final snapshot agreed. A simulated provider error surfaced.

---

## 2026-12-24

Each command shows the example entry point relative to the repository root. The offline replay ran each entry point twice in each of the development and demo environments with temporary state and simulated model responses. Network attempts were blocked. Tool inputs and service responses used local fixtures. Model choices, live services, output quality and latency remain unverified.

Imports, Ruff formatting, lint, import order, scoped mypy and the cookbook pattern check passed.

### edit_an_article.py

**Status:** PASS (offline)

**Description:** Hand an outline to a writer and the resulting draft to an editor.

`python cookbook/03_teams/01_modes/tasks/edit_an_article.py`

**Result:** All three tasks completed. The writing task included the supplied outline, followed by the editing step and the final answer.

### parallel_reviews.py

**Status:** PASS (offline)

**Description:** Run three independent reviews of one architecture in parallel.

`python cookbook/03_teams/01_modes/tasks/parallel_reviews.py`

**Result:** All three reviewer requests reached a thread barrier before any response was released. Their three reports reached the leader.

### energy_report.py

**Status:** PASS (offline)

**Description:** Link three tasks with completed prerequisites and pass the results forward.

`python cookbook/03_teams/01_modes/tasks/energy_report.py`

**Result:** The collector completed before the analyst task was created. The analyst finished before the writer task was created. Both follow-ups ran with their completed prerequisite IDs.

### revise_a_briefing.py

**Status:** PASS (offline)

**Description:** Let the leader plan a briefing and use a critic to improve it.

`python cookbook/03_teams/01_modes/tasks/revise_a_briefing.py`

**Result:** Research, writing and critique each ran as an assigned task and the leader printed a final response.

### pilot_decision.py

**Status:** PASS (offline)

**Description:** Inspect which parallel estimates reached a pilot decision.

`python cookbook/03_teams/01_modes/tasks/pilot_decision.py`

**Result:** The three independent tasks reached the same barrier. All three statuses printed as completed before the final response.

### task_mode_with_tools.py

**Status:** PASS (offline)

**Description:** Pass a source URL from a web search task to a summarizer.

`python cookbook/03_teams/01_modes/tasks/task_mode_with_tools.py`

**Result:** The web tool supplied a local result to the researcher. The summarizer task referenced that completed task and included its findings.

### async_task_mode.py

**Status:** PASS (offline)

**Description:** Await a team's plan, draft and review without blocking the caller.

`python cookbook/03_teams/01_modes/tasks/async_task_mode.py`

**Result:** The async run executed planning, writing and review tasks, then printed the returned content.

### dependency_chain.py

**Status:** PASS (offline)

**Description:** Collect three completed prerequisites for a launch plan.

`python cookbook/03_teams/01_modes/tasks/dependency_chain.py`

**Result:** All four tasks completed. The printed dependencies on the final task contained all three earlier IDs.

### custom_tools.py

**Status:** PASS (offline)

**Description:** Delegate two calculations to members with different Python tools.

`python cookbook/03_teams/01_modes/tasks/custom_tools.py`

**Result:** Parallel calculator tasks ran both Python functions. They produced $1,127.16 and $100.00 and the reporting task received both values. Six invalid arguments raised ValueError. Positive and zero interest paths also passed.

### multi_run_session.py

**Status:** PASS (offline)

**Description:** Refer to a previous task result in a second run of the same session.

`python cookbook/03_teams/01_modes/tasks/multi_run_session.py`

**Result:** The second request referenced the first model response and the analyst received the earlier result. The in-memory session contained two completed tasks and the script printed both statuses.

### streaming_events.py

**Status:** PASS (offline)

**Description:** Trace task iterations, tool calls and the leader's streamed text.

`python cookbook/03_teams/01_modes/tasks/streaming_events.py`

**Result:** One iteration contained two completed tasks. Tool events, the leader's text and the final state appeared. A simulated provider failure raised a runtime error.

## Earlier checks

An earlier style check required a docstring underline. The current cookbook format uses a short opening docstring.
