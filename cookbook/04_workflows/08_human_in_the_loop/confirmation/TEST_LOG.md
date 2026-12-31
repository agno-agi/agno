# Workflow confirmation tests

## 28 December 2026 · Local checks

Temporary data and local Python steps. No model calls.

### basic_step_confirmation.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/confirmation/basic_step_confirmation.py` from the repository root.

**Result:** Approval produced a 25 percent drop. Declining skipped the comparison and kept the final report.

---

### step_confirmation_streaming.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/08_human_in_the_loop/confirmation/step_confirmation_streaming.py` from the repository root.

**Result:** Both cases paused and then completed. Only the approved final preview added the compass reminder.

---

### basic_step_confirmation.py · 2026-12-25

**Status:** PASS (offline)

**Description:** Review the weekly ticket comparison. Both environments passed credential-free imports. Tested both choices with temporary state and network access blocked in development and demo.

**Result:** Approval printed a 25% drop. Declining skipped the comparison and still printed the weekly report.

---

## 25 December 2026 · Offline checks

Development and demo used temporary state with external connections blocked. Provider responses, where needed, were simulated.

### cookbook/04_workflows/08_human_in_the_loop/confirmation/step_confirmation_streaming.py

**Status:** PASS

**Description:** Pause a newsletter workflow and choose whether to add a reminder.

**Result:** Two approvals and three refusals resumed the original paused run. Only approvals completed Reminder. Every run produced the expected preview.

---

## 25 December 2026 · Custom functions

Offline verification in development and demo used isolated temporary directories, keyless imports and blocked network access. Both functions used real local SQLite.

### custom_function_step_confirmation.py

**Status:** PASS

**Description:** Use @pause on a custom step to ask before turning notes into a post.

**Result:** Approval wrote the Friday post. Rejection skipped writing.

---

### async_step_confirmation.py

**Status:** PASS

**Description:** Pause an async step and resume the same workflow with acontinue_run.

**Result:** The asynchronous run counted five words on approval and skipped the step on rejection.

---

## Earlier checks

Offline verification in both development and demo with network access blocked. The OpenAI Responses transport returned scripted responses. Each example used temporary SQLite and surfaced an injected model failure. No live model behavior was tested.

### step_continued_event.py

**Status:** PASS

**Description:** Approve a greeting step and watch the stream report StepContinued.

**Result:** Verified the pause, continuation and greeting in order. Declining cancelled before any model request.

---
