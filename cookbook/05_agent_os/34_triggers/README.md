# Triggers

An interface runs an agent from a chat. A trigger runs an agent, team or workflow from an event:
a new GitHub issue, a message in a Slack channel, or a time.

```python
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub
from agno.triggers import Schedule, Trigger

github = GitHub(repositories="owner/name")      # the connection: webhook secret and verification

agent_os = AgentOS(
    agents=[triager, digest],
    db=db,
    interfaces=[github],
    triggers=[
        Trigger(
            name="triage-issues",
            on=github.on("issues.opened"),
            agent=triager,
            input="Triage this issue.",
            continue_on="issue_comment.created",
        ),
        Trigger(
            name="daily-digest",
            on=Schedule("0 9 * * 1-5", timezone="Europe/London"),
            agent=digest,
            input="Write today's digest.",
        ),
    ],
)
```

| File | What it shows |
| --- | --- |
| `github_issues.py` | A new issue starts Issue Triager; a reply on the issue continues the same session. |
| `slack_messages.py` | A message in a Slack channel starts Bug Triager, with no mention; a reply in its thread continues the same session. |
| `slack_events.py` | A flagged message (an emoji reaction), a mention of the bot and someone joining a channel each start an agent. |
| `schedule.py` | A cron expression starts Digest Writer. |

## How a trigger behaves

| Part | What it does |
| --- | --- |
| `on` | The events that start a run. A source builds it: `github.on("issues.opened", "issues.reopened")`. A `Schedule` is the event when it is a time. |
| `input` | The instruction for the run. The event is added after it, inside an `<event>` block marked as information from outside. |
| `agent`, `team`, `workflow` | What runs, as an object or an id. It must be one of the AgentOS's own. |
| `continue_on` | Events that only continue a conversation the trigger started. A comment on an issue the trigger handled is a new turn in that issue's session. A comment on any other issue starts nothing. |
| `continue_input` | The instruction for a `continue_on` event, in place of `input`. Without it, the agent is told to handle the new event using the earlier conversation. The agent needs its history on for that: `Agent(add_history_to_context=True)`. |
| `ignore_own_events` | On by default: what the agent itself does on the issue, such as posting its comment, starts nothing. |
| `prepare` | A function called with the event before the run. Return `False` to skip the event, or a string to replace the instruction for it. Keep it quick: GitHub gives up on a delivery after 10 seconds. |

- **Sessions.** Events about the same issue, pull request or Slack thread share one session for a trigger. A `Schedule` trigger gets a new session each time.
- **Who may start a run.** By default only people GitHub shows as an owner, member or collaborator of the repository. `github.on(..., allow="anyone")` lets every sender through. Events from bots are ignored.
- **Filters.** `github.on(..., labels=["bug"])` takes only issues that carry one of the labels.
- **What the agent reads.** A review comes with its text and state, and a comment on a line with its file, line and code. HTML comments, which GitHub does not show, are left out. That is not a security boundary: text can be hidden in other ways, so give the agent only tools you would let the sender use. A text over 20,000 characters keeps its first and last 10,000.
- **Event names.** A name that is not a known issue or pull request event, such as `issue.opened`, is logged as a warning at start.
- **One run at a time.** With a durable queue, a comment that arrives during the first run waits for it and sees its answer. Without one, both runs go at once and the second does not see the first answer. The durable queue needs PostgreSQL or Redis.
- **Runs start in the background.** GitHub is answered `202` once the run is accepted, with the run id and session id for each trigger.
- **Redeliveries.** A delivery that is sent twice starts one run, also after a restart: each event a trigger is asked about is recorded, and a delivery reaches a trigger once. The answer for a repeat carries `"duplicate": true`.
  - When one trigger of several failed, redelivering runs only the one that failed.
  - If the cause is permanent, such as a refused run or an error in `prepare`, fix it before redelivering.
  - On a database other than PostgreSQL and SQLite nothing is recorded, so this holds only until a restart.
- **Replies.** A trigger posts nothing by itself. The agent replies with its own tools, as Issue Triager does with `comment_on_issue`.
- **Schedules.** A `Schedule` trigger turns the scheduler on and is stored as a schedule named after the trigger. Remove it from the code and it is turned off at the next start.

## The event log

Every event a trigger is asked about is recorded in `agno_trigger_events` on the AgentOS database (PostgreSQL or SQLite): what arrived, what the trigger did with it, and the run it started. An event two triggers listen for is two records.

| Status | Meaning |
| --- | --- |
| `started` | The event started a run. |
| `continued` | The event added a turn to a conversation the trigger had started. |
| `ignored` | The trigger listens for the kind and did not take this event; `reason` says why. What the sender wrote is not kept, and the record is deleted after 7 days. |
| `failed` | The run could not be started; `reason` says why. A redelivery or a replay tries again. |
| `pending` | The trigger has the event and has not answered. One left like this was cut off, e.g. by a restart. |

| Endpoint | Scope | What it returns |
| --- | --- | --- |
| `GET /triggers` | `triggers:read` | The triggers declared on this AgentOS. |
| `GET /triggers/events` | `triggers:read` | The recorded events, newest first. Filter with `trigger_name`, `status` (repeat it for several) and `event_key`. |
| `GET /triggers/events/{id}` | `triggers:read` | One event, with what its source stored. |
| `POST /triggers/events/{id}/replay` | `triggers:write` | Runs the event again as a new event that names the one it replays. |

```bash
curl "http://localhost:7777/triggers/events?status=failed"
curl -X POST "http://localhost:7777/triggers/events/<event id>/replay"
```

In the AgentOS UI the same is on the **Triggers** page, below Scheduler. The **Events** tab lists what arrived; open an event to see the run it started, the agent's answer and what was stored, and press **Replay** to run it again.

A replay runs the agent again in the same session, so whatever it did the first time, such as posting a comment, happens again.

A replay is how a Slack event that failed is run again, since Slack has nothing to redeliver. An ignored event cannot be replayed, because its content was not kept. On a database that does not store trigger events, triggers still work: nothing is recorded, these endpoints answer 503, and a redelivery is only recognized within the running process.

## Set up a repository webhook

1. Start a tunnel to your machine: `ngrok http 7777`. Copy the `https://...` URL.
2. Make a secret and export it: `export GITHUB_WEBHOOK_SECRET=$(openssl rand -hex 32)`. Print it once with `echo $GITHUB_WEBHOOK_SECRET` to paste into GitHub.
3. On GitHub, open the repository's **Settings**, then **Webhooks**, then **Add webhook**.
4. **Payload URL**: the tunnel URL followed by `/github/events`.
5. **Content type**: `application/json`. **Secret**: the value from step 2.
6. Under **Which events would you like to trigger this webhook?**, choose **Let me select individual events** and tick **Issues** and **Issue comments**.
7. Save. GitHub sends a ping; the webhook's **Recent Deliveries** tab should show a `200` with `{"status": "pong"}` once the server is running.

## Try it

```bash
export GITHUB_REPOSITORY=owner/name
export GITHUB_ACCESS_TOKEN=<a token with Issues: read and write on the repository>
export OPENAI_API_KEY=...
.venvs/demo/bin/python cookbook/05_agent_os/34_triggers/github_issues.py
```

1. Open an issue on the repository. Within a few seconds Issue Triager comments on it.
2. Reply on the issue. The agent answers again, using what was said before.
3. Connect the AgentOS UI to `http://localhost:7777` and open **Triggers**, then **Events**: one event is `started` and one is `continued`, in one session.
4. Open the `started` event and press **Replay**. The agent comments on the issue a second time, and a new event marked `REPLAY` points back to the first.

Without GitHub, `github_issues.py --check` sends the same deliveries in process and prints what each one started.

## Slack

```python
slack = Slack()                                   # no agent: it only hands events to triggers

Trigger(
    name="bug-reports",
    on=slack.on("message", channels=["#bugs"]),   # a new top-level message
    agent=triager,
    input="A bug was reported. Triage it.",
    continue_on="message.reply",                  # a reply in that thread
)
```

| Event | When | Slack's own name? | Subscribe the app to |
| --- | --- | --- | --- |
| `message` | A person posts a new top-level message in a channel the bot is in. | Yes, narrowed to top-level messages | `message.channels` |
| `message.reply` | A person replies in a thread. | No: Slack sends it as a `message` inside a thread | `message.channels` |
| `app_mention` | A person mentions the bot. | Yes | `app_mention` |
| `reaction_added` | A person adds an emoji to a message. `reactions=["rotating_light"]` takes only those emoji. | Yes | `reaction_added` |
| `member_joined_channel` | A person joins a channel the bot is in. | Yes | `member_joined_channel` |

Any other name is refused when the trigger is declared.

- A reaction's run is given the message that was reacted to, and shares a session with that message's thread.
- A mention is one event, though Slack sends it both as a message and as a mention.
- A join belongs to no thread, so each one is its own session.
- `channels` takes ids (`C0123ABC`) or names written with `#`. A name costs one lookup for each channel a message arrives in.
- Anyone in the channel can start a run, including guests and people from another organization in a shared channel. `users=["U0123ABC"]` takes only events from those member ids.
- Edits, joins, direct messages and messages from apps are never events, so the agent's own reply starts nothing.
- The run is given the message's `channel` and `thread_ts`, which is what `SlackTools.send_message_thread` needs to reply in the thread.
- A `Slack(agent=...)` that already chats keeps doing so. Messages that mention the bot stay with that agent and are not events for triggers, so `app_mention` fires only for a `Slack()` with no agent.
- Slack is answered before the run starts, so a run that could not start is not reported to Slack. It is recorded as `failed` in the event log and can be replayed from there.

Set up the Slack app:

1. At api.slack.com/apps, create an app for your workspace.
2. Under **OAuth & Permissions**, add the bot scopes `channels:history`, `chat:write` and `channels:read` (`groups:history` and `groups:read` too for private channels; `reactions:read` for reactions and `app_mentions:read` for mentions). Install the app and copy the bot token into `SLACK_TOKEN`.
3. Copy **Signing Secret** from **Basic Information** into `SLACK_SIGNING_SECRET`.
4. Start the server and `ngrok http 7777`. Under **Event Subscriptions**, set the Request URL to the tunnel URL followed by `/slack/events`, and subscribe to the bot events in the table above for the events your triggers name (`message.groups` beside `message.channels` for private channels).
5. Invite the bot to the channel: `/invite @your-app`.

```bash
export SLACK_CHANNEL="#bugs"
export OPENAI_API_KEY=...
.venv/bin/python cookbook/05_agent_os/34_triggers/slack_messages.py
```

Post in the channel: Bug Triager replies in the thread. Reply there and it answers again in the same session. `slack_messages.py --check` does the same in process, without Slack. The Slack packages come with `agno[slack]`.

## The agent's own comments

GitHub sends the agent's own comment back as `issue_comment.created`, and with a personal token it looks like a comment by you. A trigger skips it: `ignore_own_events` is on by default, and works whatever tool posted the comment. A skipped comment is not recorded, so it is not in the event log.

An event is the agent's own when both are true:

- it was made while a run for the same issue was going, or up to 2 seconds after it, and
- it was made by the account that `GITHUB_ACCESS_TOKEN` belongs to.

So your own reply continues the conversation, also when the agent posts with your token. Two things to know:

- A reply you write from that same account while the agent is working is skipped too. Other people's replies are not.
- When the agent posts with another token, give that one to the interface: `GitHub(access_token=...)`. Otherwise its comments are not recognized and it can answer itself.

A GitHub App needs none of this: its comments come from a bot account, which the interface ignores. `Trigger(ignore_own_events=False)` turns the check off.

## When something looks wrong

| What you see | Cause |
| --- | --- |
| `403 Invalid signature` in Recent Deliveries | The secret on the webhook is not the one the server was started with. |
| `200` with `"status": "ignored"`, reason "is not handled" | No trigger names that event in `on` or `continue_on`. |
| `202` with a trigger `"status": "ignored"`, reason "not shown as a member" | The sender is outside the repository. Use `allow="anyone"` to let them through. |
| `202` with reason "has started nothing for owner/name#N" | A `continue_on` event for an issue the trigger never started. |
| `500` "could not be recorded" | The run was refused. The event is recorded as `failed` with the reason. Redeliver from Recent Deliveries, or replay it. |

## Not in this version

- Nothing follows a run once it has started, so there is no `on_complete`, retry or timeout on a trigger. The run's own status is read from its session.
- GitHub, Slack and `Schedule` are the only sources. Email and a generic webhook come later with their own `.on(...)`; `Trigger` stays the same.
- Triggers are declared in code. The API and the Triggers page read them and replay their events; they do not create or change one.
