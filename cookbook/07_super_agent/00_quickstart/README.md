# Discover an agent and create a Goal

Use the [chapter setup](../README.md#start-locally). Run the first two examples from the repository root without a model key.

## Inspect the listing

```bash
python cookbook/07_super_agent/00_quickstart/discovery.py
```

[discovery.py](discovery.py) registers Daily Brief and describes it in the manifest. Look for `daily-brief` and the description in the JSON. Super Agent can use that description to decide when to call Daily Brief.

## Check the environment

```bash
python cookbook/07_super_agent/00_quickstart/diagnostics.py
```

[diagnostics.py](diagnostics.py) checks SQLite and reports whether `OPENAI_API_KEY` is set. The `env:OPENAI_API_KEY` check fails when the key is missing. It checks presence only and never prints the value. Read the individual checks if the overall report shows a warning.

## Create a Goal

Set `OPENAI_API_KEY` before starting [goals.py](goals.py). The server uses a model instance so Platform Builder can reuse the registered model. Sending a chat message makes a paid call.

```bash
python cookbook/07_super_agent/00_quickstart/goals.py
```

In a second terminal, ask Super Agent to create a Goal. Then read the saved record directly.

```bash
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=setup' -F 'stream=false' \
  -F 'message=Create a Goal to improve our documentation.'
curl -sS http://127.0.0.1:7777/company/goals
```

Look for the Goal's name and ID. Start a new conversation with the same user.

```bash
curl -sS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=review' -F 'stream=false' \
  -F 'message=What Goals are we working on?'
```

Stop and restart the server from the same directory. The Goal is still in `tmp/manager.db`. You can repeat the GET request without another model call.

Next, [give Platform Builder a calculator](../01_building/).
