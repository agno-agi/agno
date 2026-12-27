# Agent quickstart test log

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### basic_agent.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/00_quickstart/basic_agent.py` from the repository root.

**Result:** The workshop update reached the model with the original time and no search tools. The response streamed to the terminal.

---

### agent_with_instructions.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/00_quickstart/agent_with_instructions.py` from the repository root.

**Result:** The request included the Friday deadline and instructions for unassigned tasks. The scripted summary printed.

---

### agent_with_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/00_quickstart/agent_with_tools.py` from the repository root.

**Result:** The news tool requested three results from the past week. A local search fixture returned a source URL to the model.

---

## 2026-12-25 · Context and dependencies

Each example ran twice in the development environment and twice in the demo
environment using the local framework. HTTP responses were simulated and
outbound connections blocked. Live model behavior remains unverified.

### agent_with_instructions.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/00_quickstart/agent_with_instructions.py`. Extract meeting actions.

**Result:** The streaming request contained the missing-deadline rule and both named participants. The sample reply printed.

---

## 24 December 2026

All three examples ran twice in both the development and demo environments with isolated temporary directories. The OpenAI SDK received simulated streaming events. The news search used a local fixture. Each import was quiet. No live search, model quality or provider access was tested.

### basic_agent.py

**Status:** PASS (offline)

**Description:** Stream a workshop update with `python cookbook/02_agents/00_quickstart/basic_agent.py`.

**Result:** The request included Room 8. The terminal showed the sample summary with the room and start time.

---

### agent_with_instructions.py

**Status:** PASS (offline)

**Description:** Turn notes into action items with `python cookbook/02_agents/00_quickstart/agent_with_instructions.py`.

**Result:** The request contained the original meeting notes. The terminal displayed the sample action items with missing details marked.

---

### agent_with_tools.py

**Status:** PASS (offline)

**Description:** Search for a headline with `python cookbook/02_agents/00_quickstart/agent_with_tools.py`.

**Result:** Only `search_news` was offered. It requested the past week and limited the search to three results. The sample story reached the model and the terminal showed its link. A separate empty search returned the sample no-match message.

---

### agent_with_instructions.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/02_agents/00_quickstart/agent_with_instructions.py`

**Description:** Ran the meeting notes through the agent and inspected the three action items.

**Result:** The draft was assigned to Maya for Friday. Leo’s review had no deadline and the room booking was unassigned. The initial offline attempt reported a connection error despite exit code zero. The live rerun returned all three items.

---

## Previous run

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### agent_with_instructions.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates agent with instructions. Ran successfully and produced expected output.
**Result:** Completed successfully in 9s.

---

### agent_with_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates agent with tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

### basic_agent.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates basic agent. Ran successfully and produced expected output.
**Result:** Completed successfully in 2s.

---
