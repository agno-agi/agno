# Test Log -- 05_state_and_session

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### agentic_session_state.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates agentic session state. Ran successfully and produced expected output.
**Result:** Completed successfully in 20s.

---

### chat_history.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates chat history. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### dynamic_session_state.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dynamic session state. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### last_n_session_messages.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates last n session messages. Failed due to missing dependency: ModuleNotFoundError: No module named 'aiosqlite'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### persistent_session.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates persistent session. Ran successfully and produced expected output.
**Result:** Completed successfully in 17s.

---

### session_options.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session options. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### session_state_advanced.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state advanced. Ran successfully and produced expected output.
**Result:** Completed successfully in 32s.

---

### session_state_basic.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state basic. Ran successfully and produced expected output.
**Result:** Completed successfully in 13s.

---

### session_state_events.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state events. Ran successfully and produced expected output.
**Result:** Completed successfully in 13s.

---

### session_state_manual_update.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state manual update. Ran successfully and produced expected output.
**Result:** Completed successfully in 10s.

---

### session_state_multiple_users.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state multiple users. Ran successfully and produced expected output.
**Result:** Completed successfully in 32s.

---

### session_summary.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session summary. Ran successfully and produced expected output.
**Result:** Completed successfully in 23s.

---

### temporary_run.py

**Status:** PASS
**Tier:** untagged
**Description:** Runs the agent with store_run=False between two normal runs. The temporary run answered from the session history (recalled the color) and the stored run count stayed at 1; the following normal run was stored again (count 2).
**Result:** Completed successfully in 8s.

---

### search_chat_history.py

**Status:** PASS
**Tier:** untagged
**Description:** An agent with `search_chat_history=True` (no `get_chat_history`), `num_history_runs=2` and OpenAI chaining off is told a fact in turn 1 and asked for it in turn 5. It called `search_chat_history` with `staging|database|db`, got back `[turn 1 user] Our staging database is called lumen-stage-7.` and answered with it. The result said 4 turns are stored, so the run in progress is not searched.
**Result:** Completed successfully (gpt-5.6-luna, SqliteDb).

### search_chat_history_corrections.py

**Status:** PASS
**Tier:** untagged
**Description:** With `search_chat_history=True` only, the budget is stated in turn 1 (4,200) and corrected in turn 3 (6,000); with `num_history_runs=2` both are out of the window when the agent is asked for it in turn 6. In 4 of 4 runs it called `search_chat_history` with `load-test|load test|budget`, saw both turns labelled in order, and answered $6,000.
**Result:** Completed successfully (gpt-5.6-luna, SqliteDb).
