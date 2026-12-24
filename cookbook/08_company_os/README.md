# Company OS

Start with a standing Goal to keep the installation guide accurate. See how a
Project delivers one change, then ask an agent to review the next release.
Each example runs independently from the repository root.

| Lesson | Try it | Needs |
| --- | --- | --- |
| [Your first Goal](01_getting_started/) | Serve a Goal and read it over HTTP | Local SQLite |
| [Manage Goals](02_goals/) | List by owner, archive and restore | Temporary SQLite |
| [Manage Projects](03_projects/) | Publish an updated guide | Temporary SQLite |
| [Manage Tasks](04_tasks/) | Assign a writer and record review progress | Temporary SQLite |
| [Review a release](06_routines/) | Turn sample release notes into a proposed task | Local SQLite and OpenAI for a review |
| [Schedule a weekly review](06_routines/#review-a-goal-on-a-schedule) | Enable a paused Routine and keep the schedule across restarts | Local SQLite and OpenAI for a review |
| [Manage a playbook](09_files/) | Record a decision and resolve a wiki edit conflict | Temporary SQLite and aiosqlite |

Use the [demo setup](../../scripts/demo_setup.sh) for all the lessons.
The [cookbook runner](../scripts/README.md) runs the Goals, Projects and two
Files scripts offline. Run Tasks individually because it constructs an agent.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --batch
```

For more on task execution, sources and findings, see [Company in AgentOS](../05_agent_os/30_company/).
