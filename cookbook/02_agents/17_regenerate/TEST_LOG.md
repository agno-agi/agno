# Regenerate — Test Log

## 28 December 2026 · Compare three drafts

**PASS** Ran regenerate.py in both interpreters against in-memory SQLite with scripted replies. Checked three distinct run IDs, one REGENERATED draft and two COMPLETED drafts.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### regenerate.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/17_regenerate/regenerate.py` from the repository root.

**Result:** The original invitation was marked regenerated and the alternative drafts completed.

---

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### regenerate.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/17_regenerate/regenerate.py` from the repository root.

**Result:** On two executions SQLite returned three distinct runs in order. The first was regenerated and both later drafts stayed completed. Each follow-up received its new instructions.

---

### regenerate.py

**Status:** NOT RUN (requires OPENAI_API_KEY + Postgres at localhost:5532)

**Description:** Replace chain (default) and keep-both (`replace_original=False`) demos, plus steering with `additional_instructions`.

**Result:** Syntax/compile verified. The replace/keep-both status transitions are independently covered by unit tests in `libs/agno/tests/unit/agent/test_unified_continue.py` (`TestRegenerateSugar`).

---
