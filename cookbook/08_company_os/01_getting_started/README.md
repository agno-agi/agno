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
