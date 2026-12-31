# Test Log -- 03_tools

## 28 December 2026 · Callable tools and call limits

**PASS** Both environments ran all five scripts with scripted provider replies. The organizer received the extra setup tool. Switching workshop mode changed the available tool. Checked the binding preview, order lookup and all three tool choices. The [callable members example](../../03_teams/02_tools/callable_members.py) now lives with team tools.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### callable_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/callable_tools.py` from the repository root.

**Result:** The organizer received the setup tool. The attendee saw only the public workshop time.

---

### session_state_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/session_state_tools.py` from the repository root.

**Result:** The same session selected arrival and departure tools on consecutive calls.

---

### team_callable_members.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/02_tools/callable_members.py` from the repository root.

**Result:** The second request added the researcher to the writer.

---

### tools_with_literal_type_param.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/tools_with_literal_type_param.py` from the repository root.

**Result:** The A4 landscape preview and spiral binding results reached the model.

---

### tool_call_limit.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/tool_call_limit.py` from the repository root.

**Result:** Only the order status lookup ran and printed the shipped state.

---

### tool_choice.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/tool_choice.py` from the repository root.

**Result:** The three configurations ran in sequence. The named weather function returned the local forecast.

---

## 25 December 2026 · Offline replay in development and demo environments

Provider responses were simulated. External connections were blocked.

### cookbook/02_agents/03_tools/tool_choice.py

**Status:** PASS

**Description:** Try the same weather question with a blocked, optional and required lookup.

**Result:** The requests sent none, auto and a named function. Only the latter two fixtures called the tool, once each.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### callable_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/callable_tools.py` from the repository root.

**Result:** Only the organizer received `room_setup`. The scheduled time and table arrangement reached the model through local tool results.

---

### session_state_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/session_state_tools.py` from the repository root.

**Result:** The requests exposed only the greeting tool for arrival and only the farewell tool for departure. Both returned messages for Alice.

---

### tools_with_literal_type_param.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/03_tools/tools_with_literal_type_param.py` from the repository root.

**Result:** The request exposed all three sets of choices. Both preview tools ran and returned the selected settings.

---

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### tool_call_limit.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/03_tools/tool_call_limit.py`. Offer two tools and let the agent call only one.

**Result:** The model fixture requested status, then the delivery date. Only status executed. Agno returned a limit message for the next request, even though the tool schema stayed visible.

---

## 2026-12-24 · Choose members from session state

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### team_callable_members.py

**Status:** PASS (offline)

**Description:** Choose a writer or a research and writing team from each run's state.

`python cookbook/03_teams/02_tools/callable_members.py`

**Result:** The factory exposed one member then two. The writer received the researcher's findings on the second request.

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### callable_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates 01 callable tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 17s.

---

### session_state_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates 02 session state tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 7s.

---

### team_callable_members.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates 03 team callable members. Ran successfully and produced expected output.
**Result:** Completed successfully in 87s.

---

### tools_with_literal_type_param.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates using typing.Literal for tool parameters with predefined values. Tests both Toolkit methods and standalone functions with Literal type hints.
**Result:** JSON schema correctly generates enum constraints for Literal types.

---

### tool_call_limit.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates tool call limit. Ran successfully and produced expected output.
**Result:** Completed successfully in 13s.

---

### tool_choice.py

**Status:** TIMEOUT
**Tier:** untagged
**Description:** Demonstrates tool choice. Timed out after 120s - likely making many API calls or stuck.
**Result:** Timed out after 120s.

---
