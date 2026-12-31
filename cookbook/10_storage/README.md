# Storage

Build a newsletter one topic at a time. Run the [SQLite quickstart](00_quickstart/newsletter.py) twice from the repository root. It uses Agno and SQLAlchemy and runs offline. If you need the demo environment, run `./scripts/demo_setup.sh` first.

```bash
.venvs/demo/bin/python cookbook/10_storage/00_quickstart/newsletter.py
.venvs/demo/bin/python cookbook/10_storage/00_quickstart/newsletter.py "Pool opens on Saturday"
```

On the second run you should see both topics and `Saved runs: 2`. Each process opens the same database and resumes the Monday issue.

| Section | What you'll learn |
| --- | --- |
| [Quickstart](00_quickstart/) | Resume a workflow with a session ID and inspect the saved run count. |
| [Sessions](01_sessions/) | Separate users, customize tables and control how much history goes into a summary. |
| [Media](02_media/) | Save image and file bytes outside the session and retrieve them by reference. |
| [Databases](03_databases/) | Compare 13 backends with agent, team and workflow examples. |

The remaining sections include model calls and cloud writes. Read the setup for each example before running it. The [test log](TEST_LOG.md) lists the checks you can reproduce offline.
