# 24 December 2026

### custom_routine.py

**Status:** PASS

**Description:** `python cookbook/08_company_os/06_routines/custom_routine.py`. Started the loopback server and triggered one live OpenAI review of release_notes.md using the Routine API. Restarted against the same temporary SQLite database.

**Result:** Initial checks exposed a missing executor type and a disabled scheduler. With both fixed the review succeeded. One backlog task cited the release notes and proposed changing the minimum Python version from 3.9 to 3.11. The task and successful run history survived the restart.

---

### weekly_review.py

**Status:** PASS for local scheduling and persistence

**Description:** Ran `python cookbook/08_company_os/06_routines/weekly_review.py` twice on loopback with temporary SQLite and external connections blocked. Listed, resumed and paused the review through HTTP.

**Result:** The review started paused and refused a trigger with HTTP 409. Resume set a next run time. Restarting kept its ID and enabled state. The final pause succeeded. The endpoint targeted Mini Agent and automatic acceptance was off. No scheduled model run was attempted.

---

### bounded_intake.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/06_routines/bounded_intake.py` on a temporary loopback port with isolated PostgreSQL 18, the real scheduler and the durable worker. Triggered the custom review twice. No model calls.

**Result:** Both trigger responses reported success. The scheduler approved one Project and dispatched the edit. The Task reached review with the Python 3.11 change. The repeated review left one Task and zero Findings for the Routine. The first draft used the Intake template, which expects tool activity. The final example uses custom instructions for the deterministic workflow.
