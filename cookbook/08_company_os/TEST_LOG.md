# Company OS checks

[Earlier checks](HISTORY.md) use the previous AgentOS filenames. They describe the versions tested at the time.

24 December 2026

| Lesson | Result | Environment |
| --- | --- | --- |
| [Your first Goal](01_getting_started/TEST_LOG.md) | PASS | Local HTTP and SQLite across restarts |
| [Company details](01_getting_started/company_details/TEST_LOG.md) | PASS offline | SQLite and scripted chat |
| [Plan a release](01_getting_started/TEST_LOG.md) | PASS | Local setup without a model request |
| [Manage Goals](02_goals/TEST_LOG.md) | PASS | Offline SQLite |
| [Manage Projects](03_projects/TEST_LOG.md) | PASS | Offline SQLite |
| [Manage Tasks](04_tasks/TEST_LOG.md) | PASS | Offline SQLite with a registered writer |
| [Archive related work](02_goals/TEST_LOG.md) | PASS | Offline SQLite |
| [Work without a Goal and handoffs](04_tasks/TEST_LOG.md) | PASS | Offline SQLite |
| [Read a release twice](05_sources/TEST_LOG.md) | PASS | Offline SQLite and Markdown |
| [GitHub and Slack](05_sources/TEST_LOG.md) | PASS offline | Local HTTP and simulated reports |
| [Sandboxed tasks](04_tasks/TEST_LOG.md) | PASS through acceptance | PostgreSQL and simulated Redis, no executor run |
| [Queue and ownership](04_tasks/TEST_LOG.md) | PASS | Isolated PostgreSQL with SQLite and PostgreSQL records |
| [Bounded intake](06_routines/TEST_LOG.md) | PASS | Loopback HTTP, scheduled pickup and PostgreSQL |
| [Review a release](06_routines/TEST_LOG.md) | PASS | Local HTTP, SQLite and one live OpenAI review |
| [Feedback applications](10_examples/TEST_LOG.md) | PASS for offline setup and restart | PostgreSQL, no live model |
| [Weekly review](06_routines/TEST_LOG.md) | PASS | Local pause, resume and restart without model calls |
| [Findings](07_findings/TEST_LOG.md) | PASS offline | Scripted agent, scheduled local reviews and simulated Slack setup |
| [Review proposals](08_attention/TEST_LOG.md) | PASS | Temporary SQLite and 14 route tests |
| [Manage a playbook](09_files/TEST_LOG.md) | PASS | Offline SQLite and aiosqlite |
