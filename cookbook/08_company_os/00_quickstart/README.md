# Plan a release and save a Goal

Run both examples from the repository root with the [chapter setup](../README.md#start-locally). Neither requires a model key. They use different databases so you can run either one first.

## Plan a release

[plan_release.py](plan_release.py) creates a Documentation Goal, registers a website as a Source and prepares an on-demand review. Mini Agent is the default executor. The script leaves the review idle and the website untouched.

```bash
python cookbook/08_company_os/00_quickstart/plan_release.py
```

```text
Goal: Documentation
Review executor: miniagent
Project: Publish release notes proposed
Task: Draft release notes backlog
```

Change the draft title and run it again. Each run starts with an empty SQLite database. Continue to [Projects](../02_projects/) to move the release from proposed to active.

## Save a Goal across restarts

A Goal describes an ongoing responsibility. [first_goal.py](first_goal.py) declares one with the ID `documentation` and serves it on the local machine. Use sample data on this unauthenticated server.

```bash
python cookbook/08_company_os/00_quickstart/first_goal.py
```

In another terminal, read the Goal and list all Goals.

```bash
curl -sS http://127.0.0.1:7777/company/goals/documentation
curl -sS http://127.0.0.1:7777/company/goals
```

Look for `Documentation` and its objective to keep the installation guide in sync with every release. Stop the server with Ctrl+C, restart it from the same directory and repeat the requests. The same ID in `tmp/first_goal.db` gives you one Goal after both starts.

Next, [edit company details](company_details/) or [archive and restore a Goal](../01_goals/).
