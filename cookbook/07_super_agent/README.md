# Super Agent

Super Agent can find agents, run a workflow while you keep chatting and remember work across sessions. Its Platform Builder can create new agents from tools you register.

## Start locally

From the repository root, use the [demo environment](../../scripts/demo_setup.sh). These two scripts use temporary SQLite databases and make no model calls.

```bash
.venvs/demo/bin/python cookbook/07_super_agent/discovery.py
.venvs/demo/bin/python cookbook/07_super_agent/diagnostics.py
```

[Discovery](discovery.py) shows how a manifest describes Daily Brief without changing the agent's own description. [Diagnostics](diagnostics.py) checks the database and reports whether `OPENAI_API_KEY` is set. A missing key appears as a failed check. The value stays private.

## Create a Goal

Set `OPENAI_API_KEY` for the remaining examples. Conversations use paid model calls. Start one server at a time and press Ctrl+C to stop it. Each server keeps a separate SQLite database under `tmp/` in the working directory. Use these local servers only with sample data. Only [managed access](managed_access.md) requires a signed token.

```bash
.venvs/demo/bin/python cookbook/07_super_agent/basic.py
```

In another terminal, create a Goal. Check the response content and tool calls, then list the saved Goals directly.

```bash
curl -s http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=sam' -F 'session_id=setup' -F 'stream=false' \
  -F 'message=Create a Goal to improve our documentation.'
curl -s http://127.0.0.1:7777/company/goals
```

Change the session ID to `review` and ask “What Goals are we working on?” The Goal survives both a new conversation and a server restart. [Basic](basic.py) supplies a model instance that Super Agent can also register for new builds.

## Try another example

Replace `basic.py` in the command above and reuse the chat request with a new message.

| File | What to try |
| --- | --- |
| [build_agents.py](build_agents.py) | Ask “Create a calculator agent named Budget Helper.” Then ask “Run Budget Helper. What is 15% of 240?” Look for 36. The registry also supplies JSON and CSV functions for workflows. |
| [notes_and_memory.py](notes_and_memory.py) | Save the demo date in `project.md` and ask a second user to read it. Notes are shared with all users and agents given the notebook. As Sam, ask Super Agent to remember a preference for short answers, then check it from a new session with the same user ID. |
| [source_and_docs.py](source_and_docs.py) | Ask “Read basic.py and check the Agno docs for how to add knowledge.” The source tools read this directory. The docs tool connects to the Agno MCP server and can answer “How does learning work?” on its own. |
| [managed_access.py](managed_access.py) | Give Alice access to Math Helper. [Try the signed requests](managed_access.md) before chatting. |
| [background_runs.py](background_runs.py) | Start a slow investigation. [Compare polling with an automatic report](background_runs.md). |

## Recall a shipment after compaction

[Compaction](compaction.py) sends seven messages including five long notes. Summaries and tool calls can incur additional charges. Token counting may download a tokenizer on first use. The script uses a temporary SQLite database.

```bash
.venvs/demo/bin/python cookbook/07_super_agent/compaction.py
```

Look for the number of compactions and the change in token count. Compare the final answer with the original details, including account `77-4419-KX` and the Rotterdam depot. If the model searches the stored originals, the script prints the search arguments. Raise the threshold to compare how often the conversation gets summarized.

## Share a decision in Slack

[Proactive Slack](proactive_slack.py) creates a proposed onboarding Task and schedules a check every 15 minutes. It can spend model credits and post to a real channel. Everyone in that channel can read the decision. Use a dedicated test channel, invite the bot and set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET`, `AGENTOS_PROACTIVE_CHANNEL` and `OPENAI_API_KEY`. Install `slack-bolt` and `slack-sdk` in the environment if needed.

The Slack app needs `app_mentions:read`, `assistant:write`, `channels:history`, `channels:read`, `chat:write`, `im:history` and `users:read`. Each server start creates a fresh database and a new proposed Task.

```bash
.venvs/demo/bin/python cookbook/07_super_agent/proactive_slack.py
```

In a second terminal, trigger a check twice.

```bash
curl -s -X POST http://127.0.0.1:7777/schedules/agno-super-agent-proactive/trigger
```

Look for one decision about the checklist. With no new work, the second check skips the model and the post. If the bot receives Slack events, tag it in the thread to start the Task. For a different schedule, try `Proactive(channel="#test", cron="0 9 * * 1-5", timezone="Europe/London")` in place of `True`.

See the [manager settings and upgrade notes](reference.md) and [Company OS](../08_company_os/) for the underlying work records.
