# Teams test log

## 28 December 2026 · Offline execution

**Status:** PASS

**Description:** Ran each script in `cookbook/16_reasoning/04_teams/` with scripted model responses. External services were simulated.

**Result:**

- [knowledge_tool_team.py](knowledge_tool_team.py) The planner and reviewer received the booking information. A missing index stopped the example before either agent was created.
- [reasoning_finance_team.py](reasoning_finance_team.py) Model calls in order — `claude-sonnet-4-6`.

## 25 December 2026 · Model and reasoning guides

Both environments used temporary state and simulated provider responses. Live model access and external data remain unverified.

### reasoning_finance_team.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/16_reasoning/04_teams/reasoning_finance_team.py`. Run a comparison under a Claude leader.

**Result:** A planning call and both delegations ran. Sample web and historical price responses reached the members and the leader streamed a final answer.

---

## 25 December 2026 · Combine tools

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### knowledge_tool_team.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/16_reasoning/04_teams/knowledge_tool_team.py`. Have a team leader check the workshop notes and delegate planning and review.

**Result:** A real in-memory search returned room capacities. The team called both planner and reviewer and received the member responses before presenting the plan.

---

## 2026-12-24 · Offline checks

**PASS** Imported every script in a fresh working directory with credentials unset. No files appeared. The entry point checks used the demo interpreter with simulated model responses and embeddings. No live providers or external tools were called.

For live runs from the repository root, use `.venvs/demo/bin/python cookbook/16_reasoning/04_teams/<file>` after checking [setup and costs](README.md).

| File | Offline result |
| --- | --- |
| [knowledge_tool_team.py](knowledge_tool_team.py) | The leader retrieved both rooms through a search tool call. |
| [reasoning_finance_team.py](reasoning_finance_team.py) | Observed streamed fixture output. |

## Earlier results

These results predate this update. Local paths reflect the current layout.

### Structure Validation

**Status:** PASS

**Description:** Validated cookbook structure compliance and Python compilation for this directory's examples.

**Result:** Files in this directory pass structure checks and compile successfully.

---
