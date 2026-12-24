# Company OS

Start with a standing Goal to keep the installation guide accurate. See how a
Project delivers one change, then ask an agent to review the next release.
Each example runs independently from the repository root.

| Lesson | Try it | Needs |
| --- | --- | --- |
| [Your first Goal](01_getting_started/) | Serve a Goal and read it over HTTP | Local SQLite |
| [Company details](01_getting_started/company_details/) | Keep a human edit across restarts | Temporary SQLite or OpenAI for chat |
| [Plan a release](01_getting_started/#plan-a-release) | Prepare a review and a draft without starting either | Temporary SQLite |
| [Manage Goals](02_goals/) | List by owner, archive and restore | Temporary SQLite |
| [Manage Projects](03_projects/) | Publish an updated guide | Temporary SQLite |
| [Manage Tasks](04_tasks/) | Assign a writer and record review progress | Temporary SQLite |
| [Archive related work](02_goals/#archive-a-goal-and-its-work) | Restore a Goal and its Tasks together | Temporary SQLite |
| [Work without a Goal](04_tasks/#work-without-a-goal) | Compare a one-off Task with a Project | Temporary SQLite |
| [Hand off test results](04_tasks/#hand-off-test-results) | Give the next Task a note and evidence | Temporary SQLite |
| [Read a release twice](05_sources/) | Deduplicate work across two revisions | Temporary SQLite and Markdown |
| [Triage bug reports](05_sources/#run-a-review) | Turn GitHub issues or Slack threads into proposals | SQLite, OpenAI and the selected service |
| [Run tasks on a queue](04_tasks/#run-a-task-on-a-durable-queue) | Run accepted work or start from Backlog | PostgreSQL |
| [Inspect a repository](04_tasks/#inspect-a-repository-in-docker) | Choose an engineer and check the pinned checkout | PostgreSQL, Redis and Docker for execution |
| [Share a task session](04_tasks/#share-a-task-session) | Keep ownership across revisions | PostgreSQL |
| [Accept one task](06_routines/#accept-one-task-from-a-release-review) | Limit automatic approvals to a single proposal | PostgreSQL |
| [Review a release](06_routines/) | Turn sample release notes into a proposed task | Local SQLite and OpenAI for a review |
| [Schedule a weekly review](06_routines/#review-a-goal-on-a-schedule) | Enable a paused Routine and keep the schedule across restarts | Local SQLite and OpenAI for a review |
| [Report Findings](07_findings/) | Connect two pilot updates and track what needs attention | SQLite and OpenAI, optional Slack |
| [Review proposals](08_attention/) | Compare company-wide and Goal-specific counts | Temporary SQLite |
| [Explore company files](09_files/#find-and-attach-a-page) | Search across folders and attach the rules to one task | Temporary SQLite |
| [Manage a playbook](09_files/) | Record a decision and resolve a wiki edit conflict | Temporary SQLite and aiosqlite |
| [Manage tasks in chat](10_examples/task_chat/) | Start work now or later and respond to a question | PostgreSQL and OpenAI |
| [Customer feedback](10_examples/) | Compare human acceptance with a Routine policy | PostgreSQL and OpenAI |

Use the [demo setup](../../scripts/demo_setup.sh) for all the lessons.
The [cookbook runner](../scripts/README.md) runs twelve offline scripts.
Run `manage_tasks.py` separately because it constructs an agent.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --batch
```

## Reference

| Topic | Details |
| --- | --- |
| [Goal declarations and access](02_goals/reference.md) | Declare Goals, assign permissions and upgrade older deployments |
| [Weekly Mini Agent review](06_routines/mini_agent.md) | Choose the executor and authorize a scheduled review |
| [Project and task records](03_projects/work_records.md) | Understand ownership, states and transitions |
| [Playbook and Super Agent](09_files/playbook.md) | Record company decisions and share guidance |
| [Task execution and chat decisions](04_tasks/execution.md) | Run work on the queue and review it from chat |
| [Archive and restore](02_goals/archive.md) | Keep previously archived work separate during restore |
| [Heartbeat and Source readers](05_sources/reference.md) | Inspect activity and edit saved instructions |
| [Automated work and retention](06_routines/automation.md) | Schedule pickup and manage execution history |
| [Automatic acceptance and its limits](06_routines/acceptance.md) | Limit which proposals can become active work |
| [Custom Routines and discovered websites](06_routines/custom.md) | Customize discovery and reporting |
| [Routine controls and on-demand work](06_routines/controls.md) | Start, pause or resume a Routine |
| [Manager method arguments](01_getting_started/manager.md) | Use named arguments with synchronous and asynchronous managers |
| [Findings](07_findings/reference.md) | Cite evidence and manage acknowledgement and delivery |
| [File tree](09_files/reference.md) | Set permissions and choose task context |
