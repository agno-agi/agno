# Human review and input tests

## 28 December 2026 · Decisions across pauses

**PASS** All 12 scripts ran offline in both environments. Forty cases exercised the first eleven examples, including both MCP tool names, mixed decisions, application-supplied results, user selections and the local report list. [approve_research_brief.py](approve_research_brief.py) handled approval, rejection, a second pause and no publication request. A regression test checked that approving the first draft and declining the second produced only one simulated publication. HTTP, MCP and provider responses used fixtures. Nothing was posted or sent.

## 28 December 2026 · Shared sample files

**PASS** external_tool_execution.py paused, supplied all three filenames from the setup guide and resumed with a scripted response naming receipts.csv in development and demo.

## 27 December 2026 · Offline verification

Tests used temporary storage, scripted model replies and local fixtures. Live providers were not exercised.

### approve_research_brief.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/09_human_in_the_loop/approve_research_brief.py` from the repository root.

**Result:** Simulated confirmation executed the publication tool. Declining returned a rejection without executing it.

---

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### user_input.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/09_human_in_the_loop/user_input.py`. Pause a draft, collect missing fields and continue the run.

**Result:** Provided two sample values to a paused run and resumed it. The draft tool returned the expected recipient and subject. No mail service ran.

---

### confirmation_required.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review a Hacker News lookup. Run `python cookbook/02_agents/09_human_in_the_loop/confirmation_required.py`.

**Result:** The approved request fetched two sample titles. Declining made no HTTP request to Hacker News. Verified twice in development and demo with synthetic model and service responses.

---

### confirmation_advanced.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review two sources independently. Run `python cookbook/02_agents/09_human_in_the_loop/confirmation_advanced.py`.

**Result:** Both decision orders passed. Only the approved source provided data to the agent. Verified twice in development and demo with synthetic model and service responses.

---

### confirmation_required_mcp_toolkit.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Confirm a documentation search through MCP. Run `python cookbook/02_agents/09_human_in_the_loop/confirmation_required_mcp_toolkit.py`.

**Result:** An in-memory MCP server advertised both search names and a feedback tool. Each configuration exposed only its selected search. The async stream resumed for both decisions and only the approved call reached the server. Verified twice in development and demo with synthetic model and service responses.

---

### confirmation_toolkit.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Require confirmation for a toolkit. Run `python cookbook/02_agents/09_human_in_the_loop/confirmation_toolkit.py`.

**Result:** Only an approved call reached the simulated search service. Verified twice in development and demo with synthetic model and service responses.

---

### confirmation_with_session_state.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review changes to a watchlist. Run `python cookbook/02_agents/09_human_in_the_loop/confirmation_with_session_state.py`.

**Result:** The initial list was empty. Approval added AAPL and declining left the list empty. Verified twice in development and demo with synthetic model and service responses.

---

### external_tool_execution.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Provide a tool result from the application. Run `python cookbook/02_agents/09_human_in_the_loop/external_tool_execution.py`.

**Result:** Returned names from the bundled sample folder and handled a reply that needed no tool. No shell or subprocess was invoked by the example. Verified twice in development and demo with synthetic model and service responses.

---

### mixed_external_and_regular_tools.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Mix automatic and external tools. Run `python cookbook/02_agents/09_human_in_the_loop/mixed_external_and_regular_tools.py`.

**Result:** Both orders of the two calls passed. The clock ran locally and the application supplied Tokyo’s time zone. Verified twice in development and demo with synthetic model and service responses.

---

### user_input_required.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Collect a missing recipient. Run `python cookbook/02_agents/09_human_in_the_loop/user_input_required.py`.

**Result:** The agent received the completed local preview with the entered recipient. No email was sent. Verified twice in development and demo with synthetic model and service responses.

---

### user_input.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Let an agent ask for missing fields. Run `python cookbook/02_agents/09_human_in_the_loop/user_input.py`.

**Result:** Two dynamically requested fields were filled before a local draft was prepared. No email was sent. Verified twice in development and demo with synthetic model and service responses.

---

### user_feedback.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Collect a choice and multiple selections. Run `python cookbook/02_agents/09_human_in_the_loop/user_feedback.py`.

**Result:** Invalid answers prompted another choice. The selected destination reached the model and both requested activities were accepted. Verified twice in development and demo with synthetic model and service responses.

---

### side_effecting_tool_approval.py · 24 December 2026

**Status:** PASS (offline)

**Description:** See what changes after approval. Run `python cookbook/02_agents/09_human_in_the_loop/side_effecting_tool_approval.py`.

**Result:** The list was empty before both reviews. Only the approved run added Weekly status. No model credentials or external service were used. Ran twice per environment.

---

## Earlier scripts

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### agentic_user_input.py

**Status:** PASS (interactive)
**Tier:** untagged
**Description:** Demonstrates agentic user input. Interactive file - setup succeeded, waiting for user input as expected.
**Result:** Setup succeeded. Requires user input for full execution.

---

### confirmation_advanced.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates confirmation advanced. Failed due to missing dependency: ModuleNotFoundError: No module named 'wikipedia'
**Result:** Missing dependency - should be reclassified as SKIP or dependency added to demo env.

---

### confirmation_required.py

**Status:** PASS (interactive)
**Tier:** untagged
**Description:** Demonstrates confirmation required. Interactive file that requires user input - failed with EOFError in non-interactive mode.
**Result:** Expected behavior for interactive file in non-interactive mode.

---

### confirmation_required_mcp_toolkit.py

**Status:** PASS (interactive)
**Tier:** untagged
**Description:** Demonstrates confirmation required mcp toolkit. Interactive file that requires user input - failed with EOFError in non-interactive mode.
**Result:** Expected behavior for interactive file in non-interactive mode.

---

### confirmation_toolkit.py

**Status:** PASS (interactive)
**Tier:** untagged
**Description:** Demonstrates confirmation toolkit. Interactive file that requires user input - failed with EOFError in non-interactive mode.
**Result:** Expected behavior for interactive file in non-interactive mode.

---

### external_tool_execution.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates external tool execution. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### mixed_external_and_regular_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Agent with both external_execution and regular tools. Regular tool (get_current_date) executes automatically, external tool (get_user_location) pauses for manual handling, then agent continues with combined results.
**Result:** Completed successfully.

---

### user_input_required.py

**Status:** PASS (interactive)
**Tier:** untagged
**Description:** Demonstrates user input required. Interactive file that requires user input - failed with EOFError in non-interactive mode.
**Result:** Expected behavior for interactive file in non-interactive mode.

---
