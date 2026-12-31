# Slack

The `Slack` interface connects an Agent, Team, Workflow, or external agent
(Claude Code, Codex) to Slack through signed event and interaction webhooks. It
supports Slack's agent view and assistant view, streamed replies with a Stop
button, plan-mode tool cards, suggested prompts, files, workspace search,
per-thread sessions, human-in-the-loop cards, and Super Agent Task results.

## Install

```bash
uv pip install -U "agno[os,slack,sqlite]" openai ddgs
```

The `slack` extra installs `slack_bolt>=1.29` and `slack_sdk>=3.43`. Slack Bolt
receives the requests: it checks the signature, answers URL verification, and
hands each event to the interface. Use a dedicated test workspace and sample data.

The bot posts real replies. Model calls can cost money, and messages,
files or search queries can reach external providers. Use only public topics
with the research tools. The SQLite examples keep sessions and tool results
under `tmp/`. Start in a clean working directory and protect these files.

## Try a follow-up

For [basic.py](basic.py), use a test workspace and set `SLACK_TOKEN`,
`SLACK_SIGNING_SECRET` and `OPENAI_API_KEY` in the server terminal.
Starting the server connects to Slack. Messages can trigger paid model
calls and send real replies. Session history uses `tmp/slack_basic.db`.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/basic.py
```

Send “My project is Cedar” in a direct message. Ask for the project name
in the same thread, then compare a new thread. Stop with Ctrl+C. If using
Uvicorn directly, start this example with `--factory`.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | One persistent Agent; DMs versus channel mention filtering |
| `thread_followups.py` | Choose which untagged replies to answer after a mention |
| `thread_followups_decision_model.py` | Super Agent asks a decision model which untagged replies need an answer before it runs |
| `streaming_ux.py` | Loading messages, suggested prompts, task cards, long replies, and Stop |
| `slack_tools.py` | Channel history, threads, workspace search, and uploads with confirmation |
| `user_memory.py` | Cross-thread user memory with resolved Slack identity |
| `team.py` | A specialist support Team with workspace search |
| `workflow.py` | A sequential research-then-writing Workflow |
| `multiple_bots.py` | Two separately credentialed Slack apps on one AgentOS |
| `peer_agents.py` | Safe, asymmetric responses to another Slack app |
| `hitl_confirmation.py` | Confirmation before a destructive tool call |
| `hitl_user_input.py` | Structured user input collected in Slack |
| `hitl_external_execution.py` | Show tool arguments and collect an external result |
| `hitl_incident_commander.py` | Compound incident flow using all pause types |
| `access_control.py` | `users=` maps Slack users to principals; `approvers=` names who may approve or stop |
| `claude_harness.py` | A Claude Code agent with native tool approvals |
| `codex_harness.py` | A Codex agent with native command approvals |
| `sandbox_review.py` | A sandboxed Codex reviewer in a Docker container, with native approvals |
| `super_agent.py` | Super Agent starts Company Tasks and posts their results back to the thread |
| `authorize_senders.py` | Each sender runs as their own user in the user directory, with the role they hold there |

## Slack App Setup

### 1. Create the App from the Manifest

The quickest setup uses the manifest shipped with the interface,
[`manifest.json`](../../../libs/agno/agno/os/interfaces/slack/manifest.json):

1. Go to https://api.slack.com/apps and click **Create New App**.
2. Choose **From an app manifest**, select your workspace, and paste the
   manifest.
3. Replace both `https://YOUR-URL` values with your public host (see step 5).
4. Create the app, then install it to the workspace.
5. On **Basic Information**, copy the **Signing Secret**. On **OAuth &
   Permissions**, copy the **Bot User OAuth Token** (`xoxb-...`).

### 2. Agent View

The manifest turns on Slack's agent view:

```json
"features": {
    "app_home": {"messages_tab_enabled": true, "messages_tab_read_only_enabled": false},
    "agent_view": {"agent_description": "Ask me anything."}
}
```

In the agent view, people talk to the app from its Messages tab and from
threads. The interface:

- sets suggested prompts on the Messages tab when it opens (`app_home_opened`),
  when the app's Slack settings allow it (see Limits);
- streams replies with task cards and status messages;
- names a direct-message thread from its first message, once, so a title the
  user changes is kept (Slack has thread titles only in direct messages);
- stops a run when the user presses Stop (`agent_session_stopped`).

Apps built on the older assistant view keep working. Keep the `assistant_view`
feature and the `assistant_thread_started` event in that app's settings, and new
threads get their suggested prompts from that event.

### 3. Events

The manifest subscribes to these bot events:

| Event | Purpose |
|---|---|
| `app_mention` | Receive channel mentions |
| `message.im` | Receive direct messages and agent view messages |
| `app_home_opened` | Set suggested prompts when the Messages tab opens |
| `agent_session_stopped` | Stop the run when the user presses Stop |

Add these only when you need them:

| Event | Purpose |
|---|---|
| `message.channels`, `message.groups`, `message.mpim` | Answer channel and group-DM messages without a mention (`reply_to_mentions_only=False`, `reply_to_thread_after_mention=True`, or `peer_agents.py`) |
| `assistant_thread_started` | Suggested prompts on new threads of an assistant view app |

The events URL is `https://YOUR-PUBLIC-HOST/slack/events`. Slack sends a signed
URL-verification request when it is saved, so AgentOS must already be reachable.

### 4. Scopes

The manifest asks for these bot scopes:

| Scope | Purpose |
|---|---|
| `app_mentions:read` | Receive mentions in channels |
| `assistant:write` | Stream replies, set status and thread titles, and set suggested prompts |
| `chat:write` | Send replies, cards, and ephemeral notices |
| `im:history` | Receive direct messages (`message.im`); read DM threads |
| `mpim:history` | Read group-DM threads |
| `channels:history`, `groups:history` | Read public and private channel threads |
| `channels:read`, `groups:read` | Resolve public and private channel names |
| `files:read`, `files:write` | Download incoming files and upload results |
| `users:read` | Resolve Slack users and bots |
| `users:read.email` | Resolve an email identity (`resolve_user_identity=True`, `user_memory.py`) |

The history scopes are needed for two reasons. Slack delivers a message event
only when the app holds the history scope of that conversation type. And Super
Agent reads the thread (`conversations.replies`) before it posts a Task result,
to check that the result is not already there; without the scope for that
conversation type, the result is never posted.

`SlackTools.search_workspace` (`slack_tools.py`, `team.py`) also needs
`search:read.public`, `search:read.files`, and `search:read.users`; without them
Slack sends no `action_token` and search fails. Every Python file's
`Slack scopes:` line lists its exact set. Reinstall the app after changing
scopes.

### 5. Interactivity

The manifest turns interactivity on, with the request URL
`https://YOUR-PUBLIC-HOST/slack/interactions`. Approval buttons and submitted
input resume paused runs through it, and view choices send their answer
through it.

### 6. Environment Variables

```bash
export SLACK_TOKEN="xoxb-..."
export SLACK_SIGNING_SECRET="..."
export OPENAI_API_KEY="sk-..."
```

`Slack(...)` raises `ValueError` when the token or the signing secret is
missing, from the arguments or from these variables.

### 7. Route Slack requests

Use a public HTTPS proxy that forwards only `POST /slack/events` and
`POST /slack/interactions` to `127.0.0.1:7777`. For multiple apps, allow
only the corresponding event and interaction paths in the table below.
Keep the rest of AgentOS private. Start one example at a time, then save
the callback URLs in Slack with the server running so verification can finish.

### 8. Run an Example

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/basic.py
```

Send “My project is Cedar” by direct message and ask for the project name
in the same thread. In a channel, try mentioning the bot and then sending
an ordinary reply. To let it consider replies without another mention, try
`thread_followups.py` with the channel history scope and event subscription.
Each file's opening comment gives a request to try.

When done, disable the test callbacks, close the proxy and press Ctrl+C.
Stopping a script leaves its SQLite data on disk.

## Routes

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/slack/events` | URL verification and incoming Slack events |
| `POST` | `/slack/interactions` | HITL buttons, form submissions and view choices |

A request with a missing, bad, or stale signature gets `403`. Custom prefixes
replace `/slack`; each app in a multi-bot example points its event and
interaction URLs at its own prefix.

## Messages, Threads, and User Identity

With `reply_to_mentions_only=True`, the interface answers `app_mention` events
in channels and ignores other channel messages. Direct messages are always
answered. With the flag off, ordinary channel messages are answered and the
duplicate `app_mention` is ignored.

With `reply_to_thread_after_mention=True` as well, the bot follows threads
where it was mentioned or posted. Each untagged follow-up runs as its sender.
A local Agent or Team sees the opening message and up to eight recent replies,
including messages from before it joined. It can answer a follow-up or call
`skip_reply` to leave a side conversation alone. This uses the normal run
without a separate model call to decide. A skipped run can still appear in
session history, but Slack shows no loading indicator, tool card or reply.
The interface holds the first response until a regular tool starts or the
turn ends, in case the model sends text before calling `skip_reply`.
If Slack cannot refresh a thread the bot has already joined, the agent can
still answer or skip using the message and any available session history.

Super Agent can ask a decision model first. With
`OSManager(decision_model=OpenAIDecisions())`, that model reads each
untagged follow-up before Super Agent runs: the quoted thread, the new message,
and whether Super Agent posted last or waits on an approval. When the
probability that no reply is needed reaches 0.9, Super Agent does not run: no run is stored and Slack shows nothing.
Any other answer runs it as above, with `skip_reply` still on offer. So does an
error, a timeout after ten seconds or a refusal from the decision model, each
logged as a warning. The decision model judges plain short text
only. A follow-up always goes to Super Agent when it has a file, a forwarded
message or any other attachment, a link to a Slack message, or more than 800
characters, when it is under a proactive post, or when Slack could not return
its thread. Agents and teams other than Super
Agent are not asked this way.

Direct mentions and DMs do not offer `skip_reply`. Workflows, remote components
and external coding agents keep their existing behavior of answering each
eligible follow-up because they cannot accept this per-run tool.

With Super Agent and `report_finished_work=True`, a background run started from
Slack also reports its outcome in the same thread. The reply can include the
agent's output, so use a thread where everyone may see the result. Durable queue
delivery can recover missed results after a restart. Structured results appear
as JSON. If a run fails, Slack points you to AgentOS for the error details.
A result waits for the turn that started it to finish saving, even if another
tool takes more than five minutes. Until Slack confirms delivery, Super Agent
can still report the outcome on the next turn.

Each Slack thread becomes one AgentOS session:

```text
{entity_id}:{channel_id}:{thread_ts}
```

The resolver first checks the older `{entity_id}:{thread_ts}` form, so existing
history is kept. Everyone replying in one channel thread shares that session.
Each Slack message gets its own run id, so a message Slack delivers twice runs
once.

By default the run's `user_id` is the Slack member ID. With
`resolve_user_identity=True`, the interface uses the member's email when Slack
returns it and adds the display name to run metadata.
Sessions are stored under the run's `user_id`; map a member with `users=` to
see the thread under their principal.

Claude Code and Codex take one turn per session at a time: a message that
arrives while one is working gets a short "still working" reply. An Agent or
Team runs both turns.

## Streaming and Stop

Use a test Slack workspace and set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET` and
`OPENAI_API_KEY`. The app posts real messages, searches the web and can incur
model charges. Only forward the Slack callback paths to port 7777.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/streaming_ux.py
```

Select **Detailed report** to compare pip, uv and Poetry. Press Stop while
the answer streams, then stop the server with Ctrl+C. Sessions persist in
`tmp/slack_streaming.db`.

Streaming is on by default. `streaming_ux.py` shows the controls:

- `loading_messages` rotate in the status line while the run works. The agent
  view shows its own "is working" in place of `loading_text`; Slack documents
  `loading_text` as the status line of assistant-view apps.
- `suggested_prompts` show on the agent view's Messages tab and, in the
  assistant view, on new threads. The default is one prompt, "Get started" /
  "What can you help me with?".
- `task_display_mode="plan"` shows tool calls as plan cards.

A reply longer than one Slack message, or a run longer than nine minutes,
continues in a new message in the same thread; open task cards move with it.

**Stop.** Pressing Stop on a streaming reply cancels the run and ends the
message with "Stopped". Stop works for Agents, Teams, Workflows, and external
agents. Slack offers no Stop while an approval card waits; a Stop pressed just
before the run paused still stops it and freezes the card to "Stopped". Only the
person who started the run, a Slack user mapped to the same principal, or a user
in `approvers=` can stop it; anyone else who presses Stop on a streaming reply
gets a private notice.
For Super Agent on a durable queue, a message sent after a Stop waits until the
stopped reply ends at its next step; its sender gets a private notice saying so.

## Approvers and User Mapping

`access_control.py` shows both arguments:

```python
Slack(
    agent=agent,
    users={"U0123ABC": "billing-operator-1"},  # Slack member ID -> AgentOS principal
    approvers=["U0456DEF"],  # Slack member IDs who may approve or stop any run
)
```

A member ID is not the username or display name: it looks like `U0123ABC`.
In Slack, open the person's profile, click the more (⋮) button and choose
**Copy member ID**.

The example reads the token key and both member IDs from the environment:

```bash
export JWT_VERIFICATION_KEY="$(openssl rand -hex 32)"
export SLACK_OPERATOR_ID="U..."
export SLACK_APPROVER_ID="U..."
```

Use different members for the operator and approver. Set the Slack and model
credentials from step 6. From the repository root run one server.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/access_control.py
```

The module exposes an app factory. Importing it leaves the role store
untouched. Starting the server calls `app()`, configures the billing role
and opens `tmp/slack_access_control.db`. If you use Uvicorn directly, pass
`--factory` and bind to loopback.

In a test channel shared with the approver, mention the bot as the operator
and ask to cancel C-42. Deny the request from the approver account.
The sample subscription should stay active. Then message
the app from an unmapped account and look for a private refusal. SQLite
retains roles and runs after shutdown. The sample subscriptions reset when
the app is created again.

- **`approvers=`**: Slack member IDs (not emails) that may approve, deny, or stop
  any run. Without it, only the person who started the run can.
- **`users=`**: maps Slack member IDs to AgentOS principals. Each message runs
  as the mapped principal, with the roles AgentOS authorization gives it, and
  the run's `user_id` is that principal. Unless a `default_role=` applies
  under authorization, an unmapped user is told their account is not linked, and
  a disabled principal is refused. Slack requests carry no AgentOS token, so
  grants come from managed roles (`Authorization.define_role` and `assign`) or a
  provider that decides by principal; JWT scopes alone grant a mapped user
  nothing. Without `authorization=True`, the map sets each run's `user_id` and
  refuses only disabled users. A `JWTMiddleware` you add yourself, on a
  `base_app` or after `get_app()`, must list `/slack/events` and
  `/slack/interactions` in its `excluded_route_paths`.
- **`default_role=`**: the managed role a user not in `users=` gets, under
  authorization. They still act as themselves: the run's `user_id` and principal
  stay theirs (the Slack member ID, or their email with
  `resolve_user_identity=True`), and their sessions, memory and the Company work
  they do, such as creating, accepting and starting Tasks, are recorded under
  them; only the permissions come from the role, and the user directory's
  disabled switch applies to each member. It needs managed roles
  (`Authorization.define_role`): a custom `authorization_provider` sees the
  member as the principal and gets the role name in
  `AuthorizationContext.roles`. Use it where you cannot list members ahead of
  time, such as a deployment template, and define the role with what Slack
  members may do. With `resolve_user_identity=True`, a member whose Slack email
  is an AgentOS user's principal acts as that user, with the role's permissions:
  their sessions, Company work and disabled switch are that user's. Use it only
  where Slack emails can be trusted as AgentOS identities. With `users=`, the members it lists keep their
  own principal and everyone else gets these roles, so `users=` only needs the
  members who need different access. Without it and without `users=`, under
  authorization, Super Agent runs such a user with no roles: they can chat, and
  every action that needs a permission is refused. An agent, team or workflow
  other than Super Agent runs them unchecked.

```python
# trust_token_scopes keeps os.agno.com sign-ins working once a role is defined
authz = Authorization(trust_token_scopes=True)
authz.define_role(
    "slack-member",
    [
        "teams:run",
        "agents:read",
        "agents:run",
        "workflows:run",
        "company:read",
        "goals:read",
        "projects:read",
        "projects:write",
        "tasks:read",
        "tasks:write",
        "wiki:read",
        "sources:read",
    ],
)

Slack(team=agent_os.manager, default_role="slack-member")
```

## Senders as Users in the User Directory

### Try sender authorization

Use a development workspace with the event and messaging scopes above, plus `users:read` and `users:read.email`. Set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET` and `OPENAI_API_KEY`. Set `JWT_VERIFICATION_KEY` to a private, randomly generated HS256 secret of at least 32 bytes in both terminals. Use this secret only for the local demo. Model requests can incur charges.

```bash
uv pip install -e "libs/agno[os,slack]" openai
python cookbook/05_agent_os/17_slack/authorize_senders.py
```

Run these commands from the repository root in an active virtual environment. The server listens on port 7777 and stores roles and sessions in `tmp/slack_senders.db`. Expose only the required Slack routes. Send “What can you do?” from a new account and look for a private reply asking for platform access.

As the local operator, use a second terminal to grant the platform role to **your own confirmed test email**. The request replaces the current role and persists across restarts. Keep admin tokens out of logs.

```bash
python - <<'PY'
import os
from urllib.parse import quote

import httpx
from agno.os.auth import create_dev_token

email = "replace-with-your-confirmed-email"
if "@" not in email:
    raise SystemExit("Set email to your confirmed test address first.")

token = create_dev_token(
    "admin@example.com", secret=os.environ["JWT_VERIFICATION_KEY"], scopes=["agent_os:admin"]
)
response = httpx.post(
    f"http://127.0.0.1:7777/authz/subjects/{quote(email, safe='')}/roles",
    headers={"Authorization": f"Bearer {token}"},
    json={"role": "platform"},
    trust_env=False,
)
response.raise_for_status()
print(response.json()["role"])
PY
```

Repeat the message. To restore basic access, repeat the request with the role `member`. Stop the server with Ctrl+C.

The sender's identity and permissions come from the directory.

```python
member = Role("member", scopes=READ + RUN)
platform = Role("platform", scopes=READ + RUN + PLATFORM)

agent_os = AgentOS(
    db=db,
    manager=OSManager(model=model),
    authorization=Authorization(roles=[member, platform]),
    user_directory=UserDirectory(default_role=member),
)
agent_os.interfaces.append(
    Slack(team=agent_os.manager, authorize_senders=True, resolve_user_identity=True)
)
```

- **Who the sender is.** With `resolve_user_identity=True` the user id is the
  sender's confirmed Slack email, the same id as their sign-in on the web, so one
  person is one user. An email Slack has not confirmed is never used: that sender's
  user id is their Slack member ID. The app needs the `users:read` and
  `users:read.email` scopes.
- **First message.** The user is created in the user directory, as on a first
  sign-in, with the directory's default role if one is set.
- **Every message.** The user's role and disabled switch are read again, so a
  change an admin makes applies to the next message. The same holds when a
  paused run is resumed and before a Task's result is posted back.
- **Not allowed.** The sender gets a private reply that says to ask their admin.
  For Super Agent the reply asks for platform access. When their permissions
  cannot be checked, e.g. the role database is down, the message is refused.
- **Guests and people from other organizations** (shared channels) start
  disabled. An admin enables them in the user directory.
- **Other apps** are not run. Map an app in `users=` to run it as a principal.
- `users=` still names the senders it lists, and `default_role=` is the role of a
  sender who holds none.

Without `authorize_senders` nothing changes: see the next sections.

**Audit.** With `Authorization(audit=True)`, in every mode (`users=`,
`default_role=`, `authorize_senders` or none), each run, approval and Stop
decision goes to `GET /authz/decisions` as an HTTP request would, with the
sender or clicker as the actor. A sender `users=` does not link is recorded as
refused, and each Task result posted or held back as a read of
`SLACK /company/tasks/{task_id}` (`tasks:read`); a Task check that could not be
made is recorded as refused on each retry. A Stop on the whole thread records
only the runs it stops. Unlike HTTP, a Stop by someone who may not stop the run
is recorded as refused (HTTP allows the cancel, 404 under user isolation), and
so is a fail-closed directory outage (HTTP answers 503 with no row).
`GET /authz/decisions` does not return the refusal reason; an `AuditSink`
receives it.

## Workspace Search Action

`SlackTools.search_workspace` uses Slack's `assistant.search.context` action.
Slack supplies a short-lived `action_token` on agent view and assistant view
messages; the interface puts it in run metadata and the toolkit reads it at call
time. Call it from a Slack message, not a console run, and grant the three
`search:read.*` scopes. Search visibility follows the Slack user's permissions.

## Multiple Bots and Peer Apps

Slack sends each app's events to one URL. `multiple_bots.py` mounts two apps
with separate tokens, signing secrets, and prefixes on one server.

```bash
export RESEARCH_SLACK_TOKEN="xoxb-..."
export RESEARCH_SLACK_SIGNING_SECRET="..."
export ANALYST_SLACK_TOKEN="xoxb-..."
export ANALYST_SLACK_SIGNING_SECRET="..."
```

| App | Events URL | Interactions URL |
|---|---|---|
| Research | `/research/events` | `/research/interactions` |
| Analyst | `/analyst/events` | `/analyst/interactions` |

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/multiple_bots.py
```

Use different tokens and signing secrets for the two apps. Ask Research
for sources, then send those notes to Analyst for a brief. The bots share
`tmp/slack_multiple_bots.db` but use distinct thread sessions. Moving the
notes between them is an explicit step.

By default, a bot ignores messages from other apps. In [peer_agents.py](peer_agents.py),
the researcher sets `respond_to_other_apps=True` so it can answer the coordinator.
The coordinator ignores bot messages, so the researcher's reply ends the exchange.
Both apps ignore their own messages.

```bash
export COORDINATOR_SLACK_TOKEN="xoxb-..."
export COORDINATOR_SLACK_SIGNING_SECRET="..."
export RESEARCHER_SLACK_TOKEN="xoxb-..."
export RESEARCHER_SLACK_SIGNING_SECRET="..."
export RESEARCHER_SLACK_USER_ID="U..."  # researcher bot user's member ID: its profile > Copy member ID
```

Use a different bot token and signing secret for each app. The server stops
if either value is shared. Set `OPENAI_API_KEY` and invite both apps into the same test channel.
This demo posts messages to that channel thread and can make paid model
requests and web searches. It stores sessions in `tmp/slack_peer_agents.db`.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/17_slack/peer_agents.py
```

Configure the coordinator at `/coordinator/events` and
`/coordinator/interactions`, and the researcher at `/researcher/events` and
`/researcher/interactions`. Forward only these signed callback paths.
Mention the coordinator and ask it to delegate a comparison of pip and uv.
Its `ask_researcher` tool gets the channel and thread from the Slack
dependencies and mentions the configured bot. Without a Slack thread it
returns a hint. Look for the researcher's reply in the same thread.
Stop the server with Ctrl+C.

## Human-in-the-Loop

Slack renders paused tool requirements as cards and resumes the stored run
through `/slack/interactions`. The `hitl_*.py` files cover confirmation, user
input, external execution, and a compound incident flow. A second click on a
card that is already being submitted gets "Already submitted"; a card whose run
is no longer paused gets "This approval is no longer active".

Use a new sample for each run. The examples keep subscription and ticket
changes in memory. Restarting resets those samples while SQLite keeps run
history. In `hitl_user_input.py`, try a profile photo issue to open a new
ticket, then ask about the existing empty-cart issue to exercise lookup.

For `hitl_external_execution.py` and `hitl_incident_commander.py`, enter
`api-gateway Running, worker Pending` as simulated output. No cluster is
needed. Do not execute generated commands. Restarts are simulated.

`slack_tools.py` uses a 5 MiB transfer limit for sample files. It returns
downloaded content to the agent without a separate download folder.
Uploads require confirmation. Review the channel and content before
approving. A request to stay in the current channel is guidance to the
model, so deny an unexpected destination.

Team-level approval lives in
[`05_human_in_the_loop/team_approval.py`](../05_human_in_the_loop/team_approval.py);
Slack renders those requirements through the same route.

## Generated Views

Ask for a dashboard, a chart or interactive choices in a channel thread.
For example, try "Show a bar chart of open items for Juniper (2), Alder (12)
and Cedar (0). Include the total and let me choose a project to discuss."

The Slack interface describes a small reply format to the agent through its
run dependencies. The agent decides whether to use it. Ordinary text still
streams. A complete view appears together once the data has been validated.
Set `Slack(..., generated_views=False)` to disable it. It also needs
`markdown=True` (the default).

Start the reply with the view. Text after the view's closing fence is
posted as the next message. The view can include a summary, up to ten
metrics, two [native charts](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block/),
one rectangular table of strings (100 rows by 20 columns at most), ten
sections and one question. Bar, line and area charts take up to 12 series
with one value per label (up to 20). A pie takes one series with at most
12 positive values. Longer labels and series names are shortened to 20
characters and titles to 50. Slack receives a text version of the data
for clients that only read text. If Slack rejects the layout, the
interface retries as text. An invalid view is posted as plain text with
its data. A view without its closing fence is posted as "Incomplete view",
which asks for the data again as a table.

Everyone in the conversation can see the view and the answer. Only the
requester can send one of the two to five choices (up to 30 characters each).
Enable the interaction URL in step 5 of the setup above. After confirmation the agent gets
"I chose Alder" as a new turn in the original thread under the sender's
usual permissions. Every button stays on the view with its own label, and
a line under the buttons lists each choice sent ("Picked: Alder"), so anyone
reading the thread later sees every option and which were taken.
The requester can send another choice as a new turn in the same thread.
Clicking the same choice again does not run it twice. A refused or busy
choice leaves the view unchanged.
The agent needs conversation history to interpret answers.
Use choice buttons for conversation. For approvals and collecting input,
use the human-in-the-loop examples above. The generated view
accepts no custom actions, callback URLs or arbitrary Block Kit.

## Claude Code and Codex Agents

`ClaudeAgent` and `CodexAgent` run behind the same interface. With a database
and approvals on (Claude's default permission mode; Codex
`approval_policy="untrusted"` or `"on-request"`), the agent asks for approval as
its permission settings decide; Claude Code, for example, runs read-only
commands such as `ls` without asking. Slack shows the request as an Approve /
Deny card, and the click answers the agent process that is still waiting. These
runs start in the background, so a request can wait longer than a Slack event
lives.

`claude_harness.py` also needs `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`
for Claude Code:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

- A request expires after the agent's `hitl_timeout` (900 seconds by default).
  A click after that answers "This approval is no longer active."
- A restart while a request is waiting ends that run, and its card reads
  "Stopped".
- Every external agent sees the Slack channel context as a block after the
  message. A non-sandboxed agent gets it in its prompt only, and the stored run
  keeps the user's text; a sandboxed agent gets it in its input, which is stored
  with the run.

### Sandboxed Agents and Approvals

A sandboxed agent (`sandbox=DockerSandbox(...)`) with approvals on works from
Slack. The approval reaches the agent inside the container, and the rest of the
answer streams into the same thread. Two requirements:

- the agent is listed in `AgentOS(agents=[...])`;
- AgentOS has a durable queue: `queue=QueueConfig(durable=True, db=db)`.

`sandbox_review.py` runs this way. It needs the runtime image and Postgres from
[`06_coding_agents/06_sandbox`](../../06_coding_agents/06_sandbox/README.md). Give the container
read-only repository access only.

## Super Agent

[Run a sample investigation](super_agent.py) with the built-in Super Agent and a durable queue. Use a private test workspace. The bot can post real messages and the manager can incur model charges. Only the member named by `SLACK_OPERATOR_ID` is mapped to the operator. This restricts Slack senders. Keep the other HTTP routes private.

Use a dedicated PostgreSQL database. Set `COMPANY_DB_URL` to its connection URL. Tasks, sessions and queue state persist under `slack_super_agent`. Set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET`, `OPENAI_API_KEY` and `SLACK_OPERATOR_ID` in the server terminal. Follow the Slack setup above and forward only the Slack endpoint to the listener on port 7777.

```bash
uv pip install -e 'libs/agno[os,postgres,slack]' openai
python cookbook/05_agent_os/17_slack/super_agent.py
```

Starting the server leaves sample creation to you. In a second terminal with the same `COMPANY_DB_URL`, prepare one investigation.

```bash
python cookbook/05_agent_os/17_slack/super_agent.py --prepare
```

This writes a ready Task to the default Project. It waits for an explicit start. Send the printed request to the bot and ask for progress in the same thread. The sample workflow waits 60 seconds before returning a fictional cause. Set `TASK_SECONDS` on the server to change the delay. Stop it with Ctrl+C.

- When a Task will open a PR, **Start Task** approves the displayed revision,
  executor and repository. If the brief or attached context changes, Super Agent
  needs a new confirmation. A delegated approver uses their own permissions and
  is recorded as the person who accepted and started the Task. The conversation
  keeps its original owner.
- Starting a Task ends the turn with a receipt in the thread. The Task runs in
  its own session on the durable queue.
- Super Agent replies in the thread that started a Task after checking the sender
  and their current access. The result shows the outcome and how to respond.
  Slack metadata identifies the Task and attempt across restarts.
- When work starts outside Slack, Super Agent can return the result to its
  original proposal in the configured proactive channel. Everyone in the channel
  can read the result. Slack also shows the reply in the channel when the Task
  needs review, asks a question or fails. Other outcomes stay in the thread.
  The Goal and Project must still allow the post.
- The proactive check skips a review, retry or question already delivered in that
  channel. If a thread is eligible, the check allows 15 minutes for delivery
  before considering a separate channel post. A reply to the result refers
  to the current attempt.
- On a durable queue, when a restart cuts a turn off, the thread is told its
  message was not answered, and the reply left streaming is closed.

Slack serves Super Agent under `AgentOS(authorization=...)` or a
`JWTMiddleware(authorization=True)` with or without `users=`. Its tools always
check permissions there:

- a member in `users=` runs with the mapped principal's roles;
- a member not in `users=` runs with the `default_role=` roles, or, when
  it is unset and `users=` is not set, with no roles: Super Agent answers, and
  running agents, Company work and building components are refused;
- with `users=` set and no `default_role=`, a member not in it is refused.

A `JWTMiddleware` you add yourself must list `/slack/*` in
`excluded_route_paths`, because Slack signs its requests and sends no token; the
list replaces the defaults, so keep `/health` and `/docs` in it.

## Limits

- **One worker per Slack app.** Event dedupe, approval claims, and the index of
  running turns that Stop uses are kept in process. Run each Slack app on a
  single worker.
- **Slack bypasses `OS_SECURITY_KEY`.** Slack requests are verified by their
  signature, not the AgentOS key. Without `users=`, every member of the
  workspace can message the agent through Slack. Under AgentOS
  `authorization=`, Super Agent's tools still check the member's permissions,
  from `default_role=` or none.
- **Super Agent trusts the caller's `user_id` with authorization off.** A result
  is posted only into a thread holding a real Slack message by that user, but
  the user id itself is not checked. For shared workspaces, turn on
  `authorization=` with `users=`.
- **A Slack-started Task can get two replies.** Interfaces that share a bot token
  but use different sender mappings may both accept the same starting message.
  Only the configured proactive interface handles replies under proposals for
  work started outside Slack.
- **An approval decided outside Slack does not post into the thread.** When a
  Claude Code or Codex approval is decided through the AgentOS API or UI, the run
  finishes, but nothing is posted into the Slack thread; the next click on the
  card answers "This approval is no longer active". A later message in the
  thread sees the result. Pressing Stop on the card while that run is still
  running does not stop it.
- **A paused Workflow step is resolved in AgentOS.** Slack shows "Run paused —
  please resolve it in AgentOS. The result shows there, not in this thread."
  Continuing the run in AgentOS completes it, but nothing is posted into the
  Slack thread.
- **Messages-tab prompts need the agent view.** In the assistant view Slack
  refuses them (`not_agent_app`): the interface logs one warning, and prompts on
  new threads are not affected. A client may need a reload to show them.
- **A restart stops replies still running after 30 seconds.** On shutdown, each
  Slack interface waits up to 30 seconds for its running replies, one interface
  after another, then cancels the rest; each cancelled reply ends with
  "Stopped".
- **Background runs whose live events end early.** When the live events of a
  Claude Code or Codex run end before the run finishes, the interface reads the
  stored run every second for up to the agent's `hitl_timeout`; a run still
  unfinished then ends in Slack as an error, even if it finishes later.
- **Approvals inside a Team member or a Workflow step.** A Claude Code or Codex
  member, or a workflow step, that asks for permission fails before the action
  runs; see [`06_coding_agents/07_human_in_the_loop`](../../06_coding_agents/07_human_in_the_loop/README.md).
- **An expired native approval card stays clickable after a crash.** After a
  crash, a native approval card whose request expired stays clickable until
  someone clicks it; the click freezes it and ends the run.
- **Task cards past 50 tool calls.** With more than 50 tool calls running at the
  same time, task cards past 50 are not shown; every tool still runs and the
  answer is complete.

## Test Scope

`TEST_LOG.md` separates current offline checks from earlier workspace runs.
On 2026-11-12 the client actions were also checked by hand, in the agent view
and the assistant view: streaming with the status line, the thread title, a
renamed title kept, a channel mention, prompts on the Messages tab and on new
threads, Approve and Deny, the Claude Code and Codex approval cards, the
sandboxed Codex reviewer, a Team with Slack search, and a Super Agent result
posted once. Stop, which Slack shows only in the agent view, was checked on a
streaming reply and on a Workflow. While an approval card waits, Slack offers no
Stop and the card's Deny ends the run; that stop path was checked with a signed
`agent_session_stopped` event, which cancelled the run and froze the card to
"Stopped".

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Bot does not respond | Event URL is unverified, the app is not in the channel, or an event is not subscribed |
| DMs work but channel messages do not | `app_mention` is missing, or the app is not in the channel |
| Streaming returns `internal_error` | Agent view is off, `assistant:write` is missing, or the app was not reinstalled |
| No suggested prompts | `app_home_opened` is not subscribed, the Messages tab is off, the app is in the assistant view (a `not_agent_app` warning in the log), or the Slack client needs a reload |
| Stop does nothing | `agent_session_stopped` is not subscribed |
| "Your Slack account is not linked" | `users=` is set, the sender is not in it, and no `default_role=` applies (it needs authorization) |
| Workspace search reports no action token | The run did not start from a Slack message, or the app lacks the `search:read.*` scopes |
| HITL buttons do nothing | Interactivity is off or its request URL is wrong |
| Webhook returns 403 | The app's signing secret does not match the interface |
