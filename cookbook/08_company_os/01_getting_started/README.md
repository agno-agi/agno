# Your first Goal

A Goal describes an ongoing responsibility. This one asks the documentation
team to keep installation instructions current. No model or API key is needed.

Run from the repository root after [demo setup](../../../scripts/demo_setup.sh).

```bash
.venvs/demo/bin/python cookbook/08_company_os/01_getting_started/first_goal.py
```

In a second terminal, read the Goal.

```bash
curl -s http://localhost:7777/company/goals/documentation
```

Look for `Documentation` and its objective. Stop the server with Ctrl+C.
The Goal persists in `tmp/first_goal.db`. Restart and list the Goals at
`/company/goals` to see how keeping the same ID avoids duplicates.

Try declaring a second Goal with a different ID and objective.

## Plan a release

[Plan a release](plan_release.py) creates a Documentation Goal and registers
the docs website as a Source. Mini Agent is the default executor for the
on-demand review. The script prepares the review without fetching the site
or making a model call. Run it with the demo environment and no API key.

```bash
.venvs/demo/bin/python cookbook/08_company_os/01_getting_started/plan_release.py
```

Look for a proposed Project and a Task in backlog. Neither starts until
someone decides to act. The database is temporary. Continue with
[company details](company_details/) to try planning through Super Agent
or [manage a Project](../03_projects/) in Python.
