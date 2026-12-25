# Workflow tests

Offline verification in development and demo used isolated temporary directories, keyless imports and blocked network access. Model examples used scripted OpenAI Responses transports. Each surfaced a simulated provider failure. No live model behavior was tested.

### 01_step_confirmation_and_tool_confirmation.py · 2026-12-25

**Status:** PASS (offline)

**Description:** Review a workflow step before approving its preview tool.

**Result:** Rejecting the step made no model request. After step approval the stream paused separately for the tool. Only approval printed the Tokyo preview. A simulated provider error surfaced.

---

### 02_step_user_input_and_tool_confirmation.py

**Status:** PASS

**Description:** Supply a destination before reviewing an agent’s proposed flight preview.

**Result:** Kyoto appeared in the model request. Approval printed the preview, refusal skipped it and a blank city stopped before the request.

---

### 03_condition_and_tool_confirmation.py

**Status:** PASS

**Description:** Choose a release environment and review a separate preview tool after either branch.

**Result:** Production and staging each reached a separate confirmation. A refusal on either branch skipped the preview.

---

### 04_router_selection_and_tool_confirmation.py

**Status:** PASS

**Description:** Pick a notification channel, then inspect the message before previewing it.

**Result:** All three channels reached the requested preview. A refusal skipped it. A blank or invalid channel exited before a model request.

---

### 05_output_review_and_tool_confirmation.py

**Status:** PASS

**Description:** Review a sample data lookup, then approve, edit or revise the report.

**Result:** Exercised approval, refusal, edits, feedback, blank input and the two-revision limit. Only accepted or edited output reached the report.

---

### 06_loop_confirmation_and_tool_confirmation.py

**Status:** PASS

**Description:** Approve a writing loop before reviewing its draft preview tool.

**Result:** Declining the loop stopped before a request. Approval started one iteration with an independent tool decision.

---

### 07_router_confirmation_and_tool_confirmation.py

**Status:** PASS

**Description:** Confirm a router before its selector runs, then review the selected preview tool.

**Result:** The gate ran before routing. Verified both restart and scale, cancellation before routing and declining the tool.

---

### 09_multi_step_mixed_hitl.py

**Status:** PASS

**Description:** Collect a project brief, confirm planning tools and review the final plan.

**Result:** Verified project details, an early exit, cancellation, both tool decisions, edit, feedback, and the two-revision limit.

---
