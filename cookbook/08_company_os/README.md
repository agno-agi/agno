# Company OS

What has to happen before someone starts work on a release? Set a Goal to keep the installation guide current, plan a Project to publish release notes and give a writer the first Task.

## Start locally

Use the [demo setup](../../scripts/demo_setup.sh) or an existing development environment. From the repository root, [plan a release](00_quickstart/plan_release.py) with temporary SQLite. This example makes no model calls and never fetches the website.

```bash
python cookbook/08_company_os/00_quickstart/plan_release.py
```

Look for a proposed Project and a Task in the backlog. Creating these records leaves the work waiting for a decision. The [quickstart](00_quickstart/) also shows how to save a Goal and read it after a restart.

## Choose a lesson

The local examples use sample data. Check each lesson’s setup before starting a service, enabling a schedule or connecting an external account. Model calls and scheduled runs can incur charges.

| Lesson | Try it | Needs |
| --- | --- | --- |
| [Your first Goal](00_quickstart/) | Serve a Goal and read it over HTTP | Local SQLite |
| [Company details](00_quickstart/company_details/) | Keep a human edit across restarts | Temporary SQLite or OpenAI for chat |
| [Plan a release](00_quickstart/#plan-a-release) | Prepare a review and a draft without starting either | Temporary SQLite |
| [Manage Goals](01_goals/) | List by owner, archive and restore | Temporary SQLite |
| [Manage Projects](02_projects/) | Publish an updated guide | Temporary SQLite |
| [Manage Tasks](03_tasks/) | Assign a writer and record review progress | Temporary SQLite |
| [Archive related work](01_goals/#archive-a-goal-and-its-work) | Restore a Goal and its Tasks together | Temporary SQLite |
| [Work without a Goal](03_tasks/#work-without-a-goal) | Compare a one-off Task with a Project | Temporary SQLite |
| [Hand off test results](03_tasks/#hand-off-test-results) | Give the next Task a note and evidence | Temporary SQLite |
| [Read a release twice](04_sources/) | Deduplicate work across two revisions | Temporary SQLite and Markdown |
| [Triage bug reports](04_sources/#run-a-review) | Turn GitHub issues or Slack threads into proposals | SQLite, OpenAI and the selected service |
| [Run tasks on a queue](03_tasks/#run-a-task-on-a-durable-queue) | Run accepted work or start from Backlog | PostgreSQL |
| [Inspect a repository](03_tasks/#inspect-a-repository-in-docker) | Choose an engineer and check the pinned checkout | PostgreSQL, Redis and Docker for execution |
| [Share a task session](03_tasks/#share-a-task-session) | Keep ownership across revisions | PostgreSQL |
| [Accept one task](05_routines/#accept-one-task-from-a-release-review) | Limit automatic approvals to a single proposal | PostgreSQL |
| [Review a release](05_routines/) | Turn sample release notes into a proposed task | Local SQLite and OpenAI for a review |
| [Schedule a weekly review](05_routines/#review-a-goal-on-a-schedule) | Enable a paused Routine and keep the schedule across restarts | Local SQLite and OpenAI for a review |
| [Report Findings](06_findings/) | Connect two pilot updates and track what needs attention | SQLite and OpenAI, optional Slack |
| [Review proposals](07_attention/) | Compare company-wide and Goal-specific counts | Temporary SQLite |
| [Explore company files](08_files/#find-and-attach-a-page) | Search across folders and attach the rules to one task | Temporary SQLite |
| [Manage a playbook](08_files/) | Record a decision and resolve a wiki edit conflict | Temporary SQLite and aiosqlite |
| [Manage tasks in chat](09_examples/task_chat/) | Start work now or later and respond to a question | PostgreSQL and OpenAI |
| [Customer feedback](09_examples/) | Compare human acceptance with a Routine policy | PostgreSQL and OpenAI |

The [cookbook runner](../scripts/README.md) runs twelve offline scripts.
Run [manage_tasks.py](03_tasks/manage_tasks.py) separately. It registers a writer without calling the model.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --batch
```

## Run a server

Start one server at a time. Each example listens on `127.0.0.1:7777` by default. Stop it with Ctrl+C. The examples with a scheduler use that same port for callbacks. To change it, set `AGENT_OS_PORT` and use the new port in your requests. [Customer feedback](09_examples/customer_feedback/) also accepts `FEEDBACK_PORT`, which takes precedence.

A saved schedule can resume when you restart the server. Use a separate development database for exercises that accept work automatically.

## Reference

| Topic | Details |
| --- | --- |
| [Goal declarations and access](01_goals/reference.md) | Declare Goals, assign permissions and upgrade older deployments |
| [Weekly Mini Agent review](05_routines/mini_agent.md) | Choose the executor and authorize a scheduled review |
| [Project and task records](02_projects/work_records.md) | Understand ownership, states and transitions |
| [Playbook and Super Agent](08_files/playbook.md) | Record company decisions and share guidance |
| [Task execution and chat decisions](03_tasks/execution.md) | Run work on the queue and review it from chat |
| [Archive and restore](01_goals/archive.md) | Keep previously archived work separate during restore |
| [Heartbeat and Source readers](04_sources/reference.md) | Inspect activity and edit saved instructions |
| [Automated work and retention](05_routines/automation.md) | Schedule pickup and manage execution history |
| [Automatic acceptance and its limits](05_routines/acceptance.md) | Limit which proposals can become active work |
| [Custom Routines and discovered websites](05_routines/custom.md) | Customize discovery and reporting |
| [Routine controls and on-demand work](05_routines/controls.md) | Start, pause or resume a Routine |
| [Manager method arguments](00_quickstart/manager.md) | Use named arguments with synchronous and asynchronous managers |
| [Findings](06_findings/reference.md) | Cite evidence and manage acknowledgement and delivery |
| [File tree](08_files/reference.md) | Set permissions and choose task context |
