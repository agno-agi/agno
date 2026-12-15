# Agent quickstart test log

### agent_with_instructions.py (2026-12-15)

**Status:** PASS

**Test mode:** LIVE with `openai:gpt-6.1-terra` and a temporary working directory.

**Command:** `.venvs/demo/bin/python cookbook/02_agents/01_quickstart/agent_with_instructions.py`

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
