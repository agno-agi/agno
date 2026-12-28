# Tasks checks

## 28 December 2026 · Offline server checks

Used temporary SQLite, including a stand-in for PostgreSQL where needed. External requests were blocked and queue workers and scheduled runs were disabled.

| Example | Status | Result |
| --- | --- | --- |
| [execute_tasks.py](execute_tasks.py) | PASS | Passed the brief and reference into the draft step. With automation enabled, the scheduler callback matched the custom listener port. |
| [task_session_ownership.py](task_session_ownership.py) | PASS | The anonymous Goals request returned 401. The same request with a local collaborator token returned 200. Also exercised the draft step. |
| [sandboxed_engineers.py](sandboxed_engineers.py) | PASS | Checked both engineer registrations, the inspection Goal and a custom loopback port. No container or remote checkout. |

## 28 December 2026

Ran with temporary SQLite and outbound connections blocked.

| Example | Status | Result |
| --- | --- | --- |
| [manage_tasks.py](manage_tasks.py) | PASS | The writer assignment moved through ready, in progress and review. Alice’s completed list included the Windows instructions. No writer call was made. |
| [task_handoff.py](task_handoff.py) | PASS | The revised guide received the handoff note and the PowerShell test result. |
| [work_without_a_goal.py](work_without_a_goal.py) | PASS | The typo used the default Project. The query without a Goal returned two Tasks, separate from the Python version check. |

## 24 December 2026

### manage_tasks.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/03_tasks/manage_tasks.py` normally and with `-O`, without an OpenAI key, in separate temporary SQLite databases.

**Result:** The Windows update progressed from backlog through ready, in progress and in review to done. The registered writer was assigned without a model call. Alice's completed task appeared in the final list.

---

### work_without_a_goal.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/03_tasks/work_without_a_goal.py` normally and with `-O` in temporary SQLite.

**Result:** The typo used the Default Project. The typo and PowerShell tasks had no Goal, and the version check inherited its Goal.

---

### task_handoff.py

**Status:** PASS

**Description:** Ran `python cookbook/08_company_os/03_tasks/task_handoff.py` normally and with `-O` in temporary SQLite.

**Result:** The review named the Windows check, printed the activation reminder and read the attached PowerShell result. Fourteen focused framework cases covering optional Goals and task context passed, including the contents delivered to a worker. No model calls.

---

### execute_tasks.py

**Status:** PASS

**Description:** Started the AgentOS application in process. Submitted the documented requests with isolated PostgreSQL 18 and repeated them with SQLite records and a PostgreSQL queue. Enabled the one-minute scheduler in a separate PostgreSQL run.

**Result:** Both direct and accepted starts returned HTTP 202. The release note reached review, history held one run per task, board and attention reads succeeded, and a late direct start returned HTTP 409. The scheduler picked up Ready work without a run request. Related tests covered duplicate starts, queue recovery, board filters, policy checks and project completion. No model calls.

---

### task_session_ownership.py

**Status:** PASS

**Description:** Used the application in process with its own signed Alice and Bob tokens, a temporary PostgreSQL 18 queue and both PostgreSQL and SQLite record stores. Verified invalid token rejection.

**Result:** The two attempts shared Alice's session. Task transitions identified Alice and Bob in order. Both runs listed Alice as owner. Sixteen workflow authorization and ownership regression cases passed on the four SQL adapters.

### sandboxed_engineers.py

**Status** PASS through acceptance on 24 December 2026

**Description** Ran `--config-only`, then started the app with disposable
PostgreSQL 18, simulated Redis on loopback, blocked external connections
and a temporary checkpoint store.

**Result** Both agents and the git Source appeared. Separate tasks
accepted each executor and returned `ready` with `sandboxed: true`.
The queue worker started and stopped. All 33 sandbox unit tests and 40
admission tests with fixture agents passed. No coding agent, repository
clone or sandbox image ran. Live checkout, model output, real Redis and
checkpoint recovery remain unverified.
