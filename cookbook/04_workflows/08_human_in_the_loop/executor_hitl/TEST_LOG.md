# Review a tool inside a workflow

Offline verification in both development and demo with network access blocked. The OpenAI Responses transport returned scripted responses. Each example used temporary SQLite and surfaced an injected model failure. No live model behavior was tested.

### 01_agent_confirmation.py · 2026-12-25

**Status:** PASS (offline)

**Description:** Review a sample weather call from an agent step.

**Result:** Approval ran the Tokyo lookup. Refusal skipped the tool and returned the simulated decline. A provider error surfaced.

---

### 02_agent_confirmation_stream.py

**Status:** PASS

**Description:** Approve a sample weather lookup inside a streaming workflow step.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events.

---

### 03_team_in_step.py

**Status:** PASS

**Description:** Decide whether a delegated team member may use the sample weather tool.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified team delegation.

---

### 04_agent_confirmation_in_condition_step.py

**Status:** PASS

**Description:** Compare the quick branch with an approval inside the detailed branch.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events. The quick path made zero requests.

---

### 05_agent_confirmation_in_loop_step.py

**Status:** PASS

**Description:** Review a tool call inside one iteration of a batch workflow.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events.

---

### 06_agent_confirmation_in_steps_container.py

**Status:** PASS

**Description:** Resume a paused tool inside a group of steps and finish the report.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events. The report included the formatted catalog note.

---

### 07_agent_confirmation_in_router_step.py

**Status:** PASS

**Description:** Resume a routed analysis after approving the selected agent’s tool.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events. The quick path made zero requests.

---

### 08_agent_user_input_step.py

**Status:** PASS

**Description:** Supply a missing recipient before a tool prints a local payment preview.

**Result:** A fictional name produced the $50 preview. Blank input stopped before the tool ran.

---

### 09_executor_continued_event.py

**Status:** PASS

**Description:** Watch StepExecutorContinued identify the executor resuming a weather lookup.

**Result:** Approval ran the sample tool and produced a report. Rejection sent the refusal to the model and skipped the tool. Verified executor pause and continuation events.

---
