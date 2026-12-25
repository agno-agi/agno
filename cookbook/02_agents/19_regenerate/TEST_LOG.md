# Regenerate — Test Log

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### 01_regenerate.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/19_regenerate/01_regenerate.py` from the repository root.

**Result:** On two executions SQLite returned three distinct runs in order. The first was regenerated and both later drafts stayed completed. Each follow-up received its new instructions.

---

### 01_regenerate.py

**Status:** NOT RUN (requires OPENAI_API_KEY + Postgres at localhost:5532)

**Description:** Replace chain (default) and keep-both (`replace_original=False`) demos, plus steering with `additional_instructions`.

**Result:** Syntax/compile verified. The replace/keep-both status transitions are independently covered by unit tests in `libs/agno/tests/unit/agent/test_unified_continue.py` (`TestRegenerateSugar`).

---
