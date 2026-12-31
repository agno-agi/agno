# Test Log -- 14_dependencies

## 28 December 2026 · Pass values to a run

**PASS** Ran all six examples in both interpreters with outbound traffic blocked and scripted replies. Checked static substitution, the time budget, zero then two previous messages, the selected profile, removal of the project tool, unavailable stories and a headline timeout. Reproduced a rejected request printing as an answer in dependencies_on_run.py. The script now raises before printing. No live model or Hacker News requests.

## 2026-12-25 · Context and dependencies

Each example ran twice in the development environment and twice in the demo
environment using the local framework. HTTP responses were simulated and
outbound connections blocked. Live model behavior remains unverified.

### dependencies.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/dependencies.py`. Fill a static reader placeholder.

**Result:** Maya appeared in both instructions and input, with no unexpanded placeholder. The same example also resolved the placeholder using Agno 2.7.2 in an isolated compatibility check with a simulated Responses request.

---

### dependencies_on_run.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/dependencies_on_run.py`. Pass a time budget with the request.

**Result:** The additional context contained 15 and the reader’s interest in puzzles.

---

### runtime_dependencies.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/runtime_dependencies.py`. Resolve a callable with the question and session.

**Result:** The two requests contained the correct question lengths and prior message counts of zero and two. Neither appended a dependency dictionary.

---

### dependencies_in_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/dependencies_in_tools.py`. Read the current profile in a tool.

**Result:** The model could not pass a user ID to the tool. Only the selected profile reached the next request. An unknown ID returned the fallback.

---

### dynamic_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/dynamic_tools.py`. Change the tool list across two runs in one session.

**Result:** Both runs could get UTC time. Only the first had the project tool and saw Spring release.

---

### dependencies_in_context.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/14_dependencies/dependencies_in_context.py`. Inject Hacker News titles.

**Result:** A missing story left two titles. Both an HTTP error and a null story list produced an empty list without stale titles.

---

## 2026-12-24 · Add context to a single request

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### dependencies_on_run.py

**Status:** PASS (offline)

**Description:** Pass a reader profile and a time budget to one agent run.

`python cookbook/02_agents/14_dependencies/dependencies_on_run.py`

**Result:** The model input included the reader’s interest in puzzles and the 15-minute time budget.

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### dependencies_in_context.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dependencies in context. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### dependencies_in_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dependencies in tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### dynamic_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dynamic tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 3s.

---
