# Super Agent

What can Super Agent tell you about an agent before running it? Register a Daily Brief agent, give it a description in the manifest and inspect the listing that Super Agent sees.

## Start locally

Use the [demo setup](../../scripts/demo_setup.sh) or an existing Agno development environment. Run the commands from the repository root. The first example uses a temporary SQLite database and makes no model calls.

```bash
python cookbook/07_super_agent/00_quickstart/discovery.py
```

Look for `Agent description: None` followed by Daily Brief and its description in the listing. Change the manifest in [discovery.py](00_quickstart/discovery.py) and run it again. The listing changes while the agent's own description stays empty.

## Choose a task

| Section | What you can do |
| --- | --- |
| [00 Quickstart](00_quickstart/) | Check your environment, then create a Goal and find it in another conversation. |
| [01 Building](01_building/) | Build a calculator agent, give Super Agent source files or delegate a review to Claude or Codex. |
| [02 Context](02_context/) | Share a project note, keep user preferences separate and recover details from a long conversation. |
| [03 Operations](03_operations/) | Run an investigation in the background, grant access to one user or send a decision to Slack. |

Discovery and diagnostics run without credentials. Set `OPENAI_API_KEY` before chatting. Model calls can incur charges. The coding agents, hosted docs and Slack examples have additional setup or external effects described in their sections.

Start one server at a time. The examples bind to `127.0.0.1:7777` and keep separate SQLite databases in `tmp/`. Use sample data. With a clean environment only the managed access server requires a token. An existing `JWT_VERIFICATION_KEY` can enable authentication on the other servers too. Press Ctrl+C to stop a foreground server.

See [manager settings and upgrade notes](reference.md) for defaults. Continue to [Company OS](../08_company_os/) to work with Goals, Projects and Tasks directly.
