# Run work in the background and manage access

Use the [chapter setup](../README.md#start-locally). The chat exercises and automatic reports can incur model charges. Stop each server before starting the next one.

| Exercise | What to look for |
| --- | --- |
| [Investigate a failed export](background_runs.md) with [background_runs.py](background_runs.py) | Keep chatting while the workflow runs. Compare asking for the result with receiving a report automatically. |
| [Give Alice access](managed_access.md) with [managed_access.py](managed_access.py) | Compare an anonymous request with a signed request. Discovery works without a model key. |

## Share a decision in Slack

[Proactive Slack](proactive_slack.py) creates a proposed onboarding Task and schedules a check every 15 minutes. It can spend model credits and post to a real channel. Everyone in that channel can read the decision. Use a dedicated test channel, invite the bot and set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET`, `AGENTOS_PROACTIVE_CHANNEL` and `OPENAI_API_KEY`. Install `slack-bolt` and `slack-sdk` in the environment if needed.

The Slack app needs `app_mentions:read`, `assistant:write`, `channels:history`, `channels:read`, `chat:write`, `im:history` and `users:read`. Each server start creates a fresh database and a new proposed Task.

```bash
python cookbook/07_super_agent/03_operations/proactive_slack.py
```

In a second terminal, run this command twice. Let the first check finish before the second.

```bash
curl -s -X POST http://127.0.0.1:7777/schedules/agno-super-agent-proactive/trigger
```

Look for one decision about the checklist. With no new work, the second check skips the model and the post. If the bot receives Slack events, tag it in the thread to start the Task. Stop the server with Ctrl+C when you finish. For a different schedule, import `Proactive` from `agno.os` and try `Proactive(cron="0 9 * * 1-5", timezone="Europe/London")` in place of `True`.
