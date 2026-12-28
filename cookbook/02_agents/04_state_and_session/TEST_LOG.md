# Test Log -- 04_state_and_session

## 28 December 2026 · State and history

**PASS** Both interpreters ran all 18 scripts with scripted responses and temporary stores. Checked shopping list edits, hooks, user and trip isolation, metadata precedence, history with and without copies, the two-turn search window, corrected budgets and separate past-session results for Maya and Leo. [session_summary.py](session_summary.py) reused the tutor model and sent the saved summary on the next request. The research scripts restored their SQLite data on a second launch. No live model calls.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### search_chat_history.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/search_chat_history.py` from the repository root.

**Result:** The last two turns omitted the database name. The history tool recovered it from turn one.

---

### search_chat_history_corrections.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/search_chat_history_corrections.py` from the repository root.

**Result:** Both budgets fell outside the two-turn window. A search for budget returned 4,200 before the later correction to 6,000.

---

## 27 December 2026 · Offline verification

Tests used temporary storage, scripted model replies and local fixtures. Live providers were not exercised.

### research_session.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/research_session.py` from the repository root.

**Result:** Running twice restored the original revenue question from SQLite on the second run.

---

### watchlist.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/watchlist.py` from the repository root.

**Result:** The add and remove tools kept NVDA. A second run restored it without duplicates.

---

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/04_state_and_session/metadata_resolution.py

**Status:** PASS

**Description:** Compare agent defaults, stored settings and a request override.

**Result:** The three tiers matched. The request ID, channel and theme survived the final merge across sync and async calls.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### session_state_events.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/session_state_events.py` from the repository root.

**Result:** The stream ended with the reply and all three groceries in the completed event. A second invocation started fresh.

---

### session_state_manual_update.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/04_state_and_session/session_state_manual_update.py` from the repository root.

**Result:** The second request included chocolate in the state instructions. The before and after values matched the two SQLite reads on both runs.

---

## 25 December 2026 · Agent guide checks

The development and demo interpreters imported the listed scripts without credentials, stdout or working-directory changes. Tests ran in temporary directories with network access blocked and simulated provider replies. Live model behavior and external data remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [persistent_session.py](persistent_session.py) | PASS (offline) | Reopened the temporary SQLite file. Verified the previous question and reply in the second request and two then four saved messages. |

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [chat_history.py](chat_history.py)

**PASS** · Both transcripts contained the mint question. A fresh run started empty. Lookups with an unrelated user ID or a missing session ID returned no session. A simulated provider rejection surfaced as an error.

### [persistent_session.py](persistent_session.py)

**PASS** · Opened two independent SQLite connections, verified the previous question and answer in the second request, confirmed two then four stored messages and verified cleanup on rerun and error. A simulated provider rejection surfaced as an error.

### [session_options.py](session_options.py)

**PASS** · The transcript had four messages with either option. The last saved run had zero copied messages by default and two with --keep-copies. Rerunning started fresh. A simulated provider rejection surfaced as an error.

### [session_summary.py](session_summary.py)

**PASS** · Two summary updates completed. The second request included the first summary. A simulated provider rejection surfaced as an error.

---

### session_state_basic.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Save a shopping list. Run `python cookbook/02_agents/04_state_and_session/session_state_basic.py`.

**Result:** The tool added milk, eggs and bread. Reading the stored list returned those three items. Ran twice per environment with simulated model responses in development and demo.

---

### session_state_advanced.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Update groceries across turns. Run `python cookbook/02_agents/04_state_and_session/session_state_advanced.py`.

**Result:** The tools removed eggs and ignored a duplicate request for milk with different capitalization. The final lookup returned milk and bread. Ran twice per environment with simulated model responses in development and demo.

---

### session_state_multiple_users.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Separate shoppers and trips. Run `python cookbook/02_agents/04_state_and_session/session_state_multiple_users.py`.

**Result:** Only Maya’s home list contained milk and bread. Neither of the other model requests included milk. Ran twice per environment with simulated model responses in development and demo.

---

### agentic_session_state.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Use the built-in state tool. Run `python cookbook/02_agents/04_state_and_session/agentic_session_state.py`.

**Result:** The built-in tool saved three items. The next request included eggs and the second update retained only milk and bread. Ran twice per environment with simulated model responses in development and demo.

---

### dynamic_session_state.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Save a profile with a tool hook. Run `python cookbook/02_agents/04_state_and_session/dynamic_session_state.py`.

**Result:** The hook stored Tom under 789. The next tool retrieved the saved name and returned it to the model. Ran twice per environment with simulated model responses in development and demo.

---

### last_n_session_messages.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Limit past session search. Run `python cookbook/02_agents/04_state_and_session/last_n_session_messages.py`.

**Result:** The real search returned two previews from three saved sessions. The old data.db file stayed untouched. Two runs per development and demo environment used SQLite and simulated model responses.

---

### search_past_sessions.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Find a recipe in a previous session. Run `python cookbook/02_agents/04_state_and_session/search_past_sessions.py`.

**Result:** Maya’s search returned a one-turn pasta preview. Reading the full session added spaghetti to the earlier sauce details. Leo’s search returned an empty list. Two runs per development and demo environment used SQLite and simulated model responses.

---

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
