# Company OS quickstart checks

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### first_goal.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/08_company_os/00_quickstart/first_goal.py` from the repository root.

**Result:** Started the app twice in process against the same temporary database. Both the detail and list routes returned the Documentation Goal, with no duplicates.

---

### plan_release.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/08_company_os/00_quickstart/plan_release.py` from the repository root.

**Result:** Registered the website without fetching it. Mini Agent was the review executor, the Project stayed proposed and the Task stayed in backlog.

---

## 24 December 2026
### first_goal.py

**Status:** PASS

**Description:** `python cookbook/08_company_os/00_quickstart/first_goal.py`. Started the server twice on loopback using the same temporary SQLite database. Read GET /company/goals after each startup.

**Result:** The response contained one Documentation Goal with the installation guide objective after both starts. No model calls.

### plan_release.py

**Status** PASS offline

**Description** Configured a documentation review and draft using the
public Company manager. Ran once without an API key and twice with network
access blocked.

**Result** Mini Agent owned the review, the project was proposed and the
draft stayed in backlog. The 37 playbook tests covered tool access, caller
identity, schedule routing and the separation between chat and Mini Agent.
