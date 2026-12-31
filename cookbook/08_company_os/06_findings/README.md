# Findings

Sales says Northstar is waiting a month for production credentials.
Engineering just opened the sandbox to pilot customers. A Finding lets the
team share that connection and the question it raises. Does Northstar have
sandbox access?

Run [demo setup](../../../scripts/demo_setup.sh) and set `OPENAI_API_KEY`.
Each review sends the relevant updates to OpenAI and can incur charges.
Use only fictional or approved inputs.

## Report a Finding from an agent

```bash
.venvs/demo/bin/python cookbook/08_company_os/06_findings/agent_findings.py
```

Look for two rows at the end. The interview about CSV exports belongs to
the company and should still be awaiting review. The pilot belongs to the
`pilots` Goal. Sam acknowledges it after the researcher reads
[Engineering's update](engineering.md). The database is temporary.

## Compare two Sources

Start [the review server](pilot_review.py) from the repository root. It
saves history in `tmp/pilot-review.db`. Use one local server at a time and
stop it with Ctrl+C.

```bash
.venvs/demo/bin/python cookbook/08_company_os/06_findings/pilot_review.py
```

In a second terminal, copy the ID of `pilots.review-pilot` from the list.
Replace `ROUTINE_ID` and trigger the on-demand review. Wait for it to finish.

```bash
base=http://127.0.0.1:7777/company
curl -s "$base/routines?goal_id=pilots"
curl -s -X POST "$base/routines/ROUTINE_ID/trigger"
curl -s "$base/attention/items?kind=finding"
```

Copy the Attention item's `record_id` into `FINDING_ID`. Check that the
Finding cites both [Sales](sales.md) and [Engineering](engineering.md)
before clearing it from shared Attention.

```bash
curl -s "$base/findings/FINDING_ID"
curl -s -X POST "$base/findings/FINDING_ID/acknowledge"
curl -s -X POST "$base/routines/ROUTINE_ID/trigger"
curl -s "$base/attention/items?kind=finding"
curl -s "$base/goals/pilots/findings"
curl -s "$base/tasks?goal_id=pilots"
```

With the same discovery key, the history keeps one acknowledged Finding.
The inbox should stay quiet. This Routine has no skill to propose tasks.
On later runs, check history first if the inbox is empty.

## Send a Finding to Slack

[The Slack server](slack_findings.py) can post real messages to everyone
in the destination channel. Use a dedicated test workspace. Install
`slack-bolt` in the environment you run, set `SLACK_TOKEN` and
`SLACK_SIGNING_SECRET`, and invite the bot to the test channel.
Grant the app permission to read channel info and history and post messages.
Set `AGENTOS_PROACTIVE_CHANNEL` to the destination. Without it the server
stops before creating a database or starting a schedule.
Start with the two Markdown files as input.

```bash
AGENTOS_PROACTIVE_CHANNEL='#pilot-demo' python cookbook/08_company_os/06_findings/slack_findings.py
```

List and trigger the Routine as above. Leave the Finding pending. Super
Agent checks every 15 minutes. To request a check now, run

```bash
curl -s -X POST http://127.0.0.1:7777/schedules/agno-super-agent-proactive/trigger
```

A confirmed post clears shared Attention and keeps the Finding in history.
If Slack events are configured, tag the bot in a reply and ask whether
Northstar has sandbox access. Stop with Ctrl+C. Each start uses a fresh
`tmp/slack-pilot-*.db` so earlier discoveries stay out of the new channel.

To use Slack for input as well, invite the bot to two other test channels.
Post the sample updates as top-level messages within the last hour. Only
choose channels whose contents can be shared with the whole destination
audience and the model provider. The destination cannot be a Source.

```bash
PILOT_CHANNELS='#demo-sales #demo-engineering' AGENTOS_PROACTIVE_CHANNEL='#pilot-demo' python cookbook/08_company_os/06_findings/slack_findings.py
```

See [the Findings reference](reference.md) for access, history and delivery rules.
