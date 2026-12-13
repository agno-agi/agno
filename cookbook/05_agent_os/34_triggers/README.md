# Triggers

An interface runs an agent from a chat. A trigger runs an agent, team or workflow from an event:
a new GitHub issue, or a time.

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
| `schedule.py` | A cron expression starts Digest Writer. |

## How a trigger behaves

| Part | What it does |
| --- | --- |
| `on` | The events that start a run. A source builds it: `github.on("issues.opened", "issues.reopened")`. A `Schedule` is the event when it is a time. |
| `input` | The instruction for the run. The event is added after it, inside an `<event>` block marked as information from outside. |
| `agent`, `team`, `workflow` | What runs, as an object or an id. It must be one of the AgentOS's own. |
| `continue_on` | Events that only continue a conversation the trigger started. A comment on an issue the trigger handled is a new turn in that issue's session. A comment on any other issue starts nothing. |
| `prepare` | A function called with the event before the run. Return `False` to skip the event, or a string to replace the input for it. |

- **Sessions.** Events about the same issue or pull request share one session for a trigger. A `Schedule` trigger gets a new session each time.
- **Who may start a run.** By default only people GitHub shows as an owner, member or collaborator of the repository. `github.on(..., allow="anyone")` lets every sender through. Events from bots are ignored.
- **Filters.** `github.on(..., labels=["bug"])` takes only issues that carry one of the labels.
- **Runs start in the background.** GitHub is answered `202` once the run is accepted, with the run id and session id for each trigger.
- **Redeliveries.** A delivery GitHub sends twice starts one run. Across a restart this holds only with a durable queue: `AgentOS(queue=QueueConfig(durable=True))`.
- **Replies.** A trigger posts nothing by itself. The agent replies with its own tools, as Issue Triager does with `comment_on_issue`.
- **Schedules.** A `Schedule` trigger turns the scheduler on and is stored as a schedule named after the trigger. Remove it from the code and it is turned off at the next start.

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
3. Connect the AgentOS UI to `http://localhost:7777` and open Issue Triager's sessions: both turns are in one session.

Without GitHub, `github_issues.py --check` sends the same deliveries in process and prints what each one started.

## The agent answering itself

`github_issues.py` posts with a personal token, so GitHub sends the agent's own comment back as a comment by a person, and `continue_on` would start another turn for it. The cookbook ends each comment with a hidden marker and skips those in `prepare`. Posting through a GitHub App avoids this: its comments come from a bot account, which the interface ignores.

## When something looks wrong

| What you see | Cause |
| --- | --- |
| `403 Invalid signature` in Recent Deliveries | The secret on the webhook is not the one the server was started with. |
| `200` with `"status": "ignored"`, reason "is not handled" | No trigger names that event in `on` or `continue_on`. |
| `202` with a trigger `"status": "ignored"`, reason "not shown as a member" | The sender is outside the repository. Use `allow="anyone"` to let them through. |
| `202` with reason "has started nothing for owner/name#N" | A `continue_on` event for an issue the trigger never started. |
| `500` "could not be recorded" | The run was refused. The server log names the trigger and the reason. Redeliver from Recent Deliveries. |

## Not in this version

- No stored log of deliveries and no replay from AgentOS; use GitHub's Recent Deliveries to redeliver.
- GitHub and `Schedule` are the only sources. Slack, email and a generic webhook come later with their own `.on(...)`; `Trigger` stays the same.
- Triggers are declared in code. There is no API or UI page to create one.
