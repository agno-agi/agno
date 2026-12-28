# Company OS checks

[Earlier checks](HISTORY.md) use the previous AgentOS filenames. They describe the versions tested at the time.

## 28 December 2026 · Server checks

**Status:** PASS (offline)

**Description:** Imported all 30 Python files without credentials. Compared registered agents, teams, workflows, interfaces and Goals before and after deferring startup. Inspected local endpoints, the release workflow and both Findings scopes.

**Result:** All 30 imported in isolation. The 14 server configurations after the quickstart retained their registrations. Checked the two quickstart servers through restart. All ten Company OS cookbook tests passed. See the section logs for simulations and limits. No live model, Slack, GitHub, Docker, PostgreSQL, Redis or queue worker ran.

## 28 December 2026

**Status:** PASS (quickstart and local exercises)

**Description:** Used temporary databases and blocked external requests. Ran the 12 scripts listed in the local batch, plus [the task lifecycle](03_tasks/manage_tasks.py) and both [quickstart servers](00_quickstart/TEST_LOG.md). The chat exercise used a scripted model.

**Result:** The Goal and company details survived restarts. The review stayed unstarted, the task lifecycle reached done and two scans of one source left a single backlog item. The cookbook tooling and Company OS quickstart suites passed 377 tests.

```bash
python -m pytest cookbook/scripts/tests libs/agno/tests/integration/os/test_company_os_cookbooks.py
```

## 24 December 2026

| Lesson | Result | Environment |
| --- | --- | --- |
| [Your first Goal](00_quickstart/TEST_LOG.md) | PASS | Local HTTP and SQLite across restarts |
| [Company details](00_quickstart/company_details/TEST_LOG.md) | PASS offline | SQLite and scripted chat |
| [Plan a release](00_quickstart/TEST_LOG.md) | PASS | Local setup without a model request |
| [Manage Goals](01_goals/TEST_LOG.md) | PASS | Offline SQLite |
| [Manage Projects](02_projects/TEST_LOG.md) | PASS | Offline SQLite |
| [Manage Tasks](03_tasks/TEST_LOG.md) | PASS | Offline SQLite with a registered writer |
| [Archive related work](01_goals/TEST_LOG.md) | PASS | Offline SQLite |
| [Work without a Goal and handoffs](03_tasks/TEST_LOG.md) | PASS | Offline SQLite |
| [Read a release twice](04_sources/TEST_LOG.md) | PASS | Offline SQLite and Markdown |
| [GitHub and Slack](04_sources/TEST_LOG.md) | PASS offline | Local HTTP and simulated reports |
| [Sandboxed tasks](03_tasks/TEST_LOG.md) | PASS through acceptance | PostgreSQL and simulated Redis, no executor run |
| [Queue and ownership](03_tasks/TEST_LOG.md) | PASS | Isolated PostgreSQL with SQLite and PostgreSQL records |
| [Bounded intake](05_routines/TEST_LOG.md) | PASS | Loopback HTTP, scheduled pickup and PostgreSQL |
| [Review a release](05_routines/TEST_LOG.md) | PASS | Local HTTP, SQLite and one live OpenAI review |
| [Feedback applications](09_examples/TEST_LOG.md) | PASS for offline setup and restart | PostgreSQL, no live model |
| [Weekly review](05_routines/TEST_LOG.md) | PASS | Local pause, resume and restart without model calls |
| [Findings](06_findings/TEST_LOG.md) | PASS offline | Scripted agent, scheduled local reviews and simulated Slack setup |
| [Review proposals](07_attention/TEST_LOG.md) | PASS | Temporary SQLite and 14 route tests |
| [Manage a playbook](08_files/TEST_LOG.md) | PASS | Offline SQLite and aiosqlite |
