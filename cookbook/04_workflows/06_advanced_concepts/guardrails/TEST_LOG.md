# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/guardrails

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### prompt_injection.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/guardrails/prompt_injection.py` from the repository root.

**Result:** The default question stopped before a model request. A science question reached the quiz writer and returned the scripted quiz.

---

### prompt_injection.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/guardrails/prompt_injection.py`. Run the default example, then append `"Why is the sky blue?"`.

**Result:** In both environments, four matching phrases stopped before any model request. With simulated model responses, the clean question reached the quiz writer. Matching input stopped the workflow in its first step.

---

Generated: 2026-02-08 16:39:09

### prompt_injection.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ERROR Validation failed: Potential jailbreaking or prompt injection detected.

---
