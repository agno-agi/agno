# 07_super_agent/03_operations checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### background_runs.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/03_operations/background_runs.py` from the repository root.

**Result:** Started a shortened Investigator workflow in the running app. Sent a second message and retrieved the old IAM role from the workflow by run ID. Automatic reports were off.

---

### managed_access.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/03_operations/managed_access.py` from the repository root.

**Result:** The authorization regression exercised anonymous, wrong audience, Alice and Bob requests, rejected publication and checked that Alice could read only her own session.

---

### proactive_slack.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/07_super_agent/03_operations/proactive_slack.py` from the repository root.

**Result:** Missing or blank channels failed before database creation. A configured example proposed the checklist Task. Two checks produced one scripted model call and one simulated Slack message.

---
