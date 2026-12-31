# AgentSystems Notary checks

## 28 December 2026 · Preview and publication guards

**PASS** Both interpreters exercised record_run.py in preview, eight setup failures and two simulated hook paths. No live model, wallet, signing or storage operations.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### record_run.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/92_integrations/agentsystems_notary/record_run.py` from the repository root.

**Result:** The preview used no credentials. Seven missing values and a missing key file stopped the publication path. A substitute Notary adapter exercised both hooks and a simulated storage failure. The answer still completed after that failure. No actual signing, publication, login or remote storage was tested.

---
