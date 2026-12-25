# Resume a reviewed greeting

## 25 December 2026 · Custom functions

Offline verification in development and demo used isolated temporary directories, keyless imports and blocked network access. Both functions used real local SQLite.

### 02_custom_function_step_confirmation.py

**Status:** PASS

**Description:** Use @pause on a custom step to ask before turning notes into a post.

**Result:** Approval wrote the Friday post. Rejection skipped writing.

---

### 04_async_step_confirmation.py

**Status:** PASS

**Description:** Pause an async step and resume the same workflow with acontinue_run.

**Result:** The asynchronous run counted five words on approval and skipped the step on rejection.

---

## Earlier checks

Offline verification in both development and demo with network access blocked. The OpenAI Responses transport returned scripted responses. Each example used temporary SQLite and surfaced an injected model failure. No live model behavior was tested.

### 04_step_continued_event.py

**Status:** PASS

**Description:** Approve a greeting step and watch the stream report StepContinued.

**Result:** Verified the pause, continuation and greeting in order. Declining cancelled before any model request.

---
