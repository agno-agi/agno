# Microsoft Teams

The `MSTeams` interface connects an Agent, Team, or Workflow to Microsoft Teams
personal chats through the Bot Framework. It verifies each inbound request, maps
Teams users to AgentOS users and sessions, reads pasted images and uploaded
files, and replies in the same chat. These examples focus on behavior that is
specific to Teams rather than repeating generic Agent, Team, or Workflow
patterns.

## Install

The interface needs Python 3.11 or newer. Replies go out through the Microsoft
Teams Python SDK (`microsoft-teams-apps`). Install the optional extra:

```bash
pip install -U "agno[msteams]"
```

On Python 3.9 and 3.10 the extra still installs, but importing the interface
raises an `ImportError` that names the required version.

Importing the Teams SDK loads the nearest `.env` file into the environment
without overriding variables already set. Set `PYTHON_DOTENV_DISABLED=1` in the
process environment to turn this off (python-dotenv 1.2 or newer).

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One persistent Agent on the default `/msteams` interface |
| `team.py` | Route requests to a specialist Team |
| `workflow.py` | Run a research-then-writing Workflow |
| `reasoning_agent.py` | Show the Agent's reasoning steps before the final reply |
| `proactive_alert.py` | Push a message to a user's personal chat with `asend_alert` |
| `multiple_bots.py` | Two app registrations with per-bot credentials and prefixes |
| `authorize_senders.py` | Run each Teams sender as their own AgentOS user, with a default role and a `users=` mapping |

## Prerequisites

All examples require an Azure Bot registration, a single-tenant Microsoft Entra
ID application with a client secret, and a public HTTPS endpoint that the Bot
Connector can reach.

| Variable | Purpose |
|---|---|
| `MICROSOFT_APP_ID` | Bot Framework application ID |
| `MICROSOFT_APP_PASSWORD` | Client secret for the Bot Framework application |
| `MICROSOFT_APP_TENANT_ID` | Your organization's Entra tenant ID |
| `OPENAI_API_KEY` | Model calls in all examples |
| `ALERT_USER_ID` | Recipient of `proactive_alert.py`'s alert |

## Configure Microsoft

1. In the Azure Portal create an **Azure Bot** resource with **Single Tenant**
   as the app type. Copy the **App tenant ID**.
2. Copy the **Microsoft App ID** from the bot's **Configuration** page.
3. Create a client secret: **Configuration > Manage Password**, which opens the
   app registration's **Certificates & secrets**, then **New client secret**.

   > Copy the **Value** column, not **Secret ID**. Only the Value works, and it
   > is masked as soon as you navigate away. Sending the Secret ID fails as
   > `AADSTS7000215: Invalid client secret provided`, and only on the outbound
   > leg: inbound messages still arrive, which makes it look like a delivery
   > problem rather than a credential one.

4. Set the **Messaging endpoint** to
   `https://your-public-domain/msteams/messages`.
5. Under **Channels**, add the **Microsoft Teams** channel.
6. Start the example and expose port 7777 through an HTTPS tunnel or a
   deployment. The endpoint must be reachable when Teams delivers the first
   message, because the Bot Connector times out after about fifteen seconds.

```bash
export MICROSOFT_APP_ID="..."
export MICROSOFT_APP_PASSWORD="..."       # the secret Value, not the Secret ID
export MICROSOFT_APP_TENANT_ID="..."
export OPENAI_API_KEY="..."
```

Verify the credentials before sending a message. This is the same token request
the interface makes for every reply:

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  -X POST "https://login.microsoftonline.com/$MICROSOFT_APP_TENANT_ID/oauth2/v2.0/token" \
  -d "grant_type=client_credentials" \
  -d "client_id=$MICROSOFT_APP_ID" \
  -d "client_secret=$MICROSOFT_APP_PASSWORD" \
  -d "scope=https://api.botframework.com/.default"
```

`200` means replies will send. `401` means the secret is wrong, and `400` means
the tenant or app ID is wrong; drop the `-o /dev/null` to read Microsoft's
error.

## Install the Bot in Teams

Once the Teams channel is connected, open a personal chat with the bot:

```text
https://teams.microsoft.com/l/chat/0/0?users=28:<your-app-id>
```

That is the same link the channel's **Open in Teams** action produces.

The bot works in personal chats only. In a group chat or channel it answers "I
only work in personal chats for now. Please message me directly." and runs
nothing.

For file uploads, upload an app package under **Apps > Manage your apps > Upload
an app**: a `manifest.json` with `supportsFiles: true` on the bot entry and
`scopes` of `personal`, plus a 192x192 color icon and a 32x32 transparent
outline icon, zipped with all three at the root. Set the bot entry's `botId` to
the app ID and give the manifest's `id` a fresh GUID; reusing the app ID for
both is refused with "the app's external ID is already being used".

To list `/new` in the chat's command menu, add a `commandLists` entry to the
same bot entry:

```json
"commandLists": [
  {
    "scopes": ["personal"],
    "commands": [{"title": "/new", "description": "Start a fresh conversation"}]
  }
]
```

## Endpoints

Every single-interface example uses the default prefix:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/msteams/status` | Reports interface availability |
| `POST` | `/msteams/messages` | Accepts signed Bot Framework activities |

The default prefix is `/msteams` (not `/teams`) because AgentOS already exposes
`/teams/*` for its multi-agent Team resource.

AgentOS also exposes `/health`, `/config`, and its normal REST surface.

`multiple_bots.py` mounts the same two routes under `/basic` and `/research`.

## Run an Example

```bash
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/team.py
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/workflow.py
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/reasoning_agent.py
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py
.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/multiple_bots.py
```

Only one standalone example should bind to port 7777 at a time.

## Sessions and Commands

Each personal chat's session is keyed `msteams:<entity_id>:<conversation.id>`.
Each run passes the sender's `user_id`: with app credentials, the checked
sender's principal (`<tenant-id>:<object-id>` by default, see [Sender
Authorization](#sender-authorization)); without them, the Entra `aadObjectId`
when available, or the Teams user ID otherwise. The model also receives the
sender's display name, Teams user ID (the `aadObjectId`, never the principal),
and conversation ID, so it knows who is speaking.

`/new` starts a fresh session for that chat with a suffixed key; the previous
one is kept. An entity without a local session store answers "Starting a new
conversation isn't available for this bot."

Like Slack, a bot mention that opens or closes the message is removed, and one
inside a sentence keeps the bot's name. A message that only mentions the bot
gets a greeting without running the entity.

## Streaming

Replies from an Agent or Team stream into one message as they are written, with
a short status such as `Running web_search` until the first words arrive. A
Workflow shows its running step as the status and sends its result at the end.
Set `MSTeams(streaming=False)` to send every reply at the end.

These always send at the end:
- an Agent or Team with `post_hooks` (output guardrails), so the reply is sent
  already rewritten;
- remote entities;
- `show_reasoning=True`.

A streamed reply longer than one message, or still streaming near Teams'
ten-minute stream limit, continues in a new message marked _(continued)_.

## Sender Authorization

By default (`authorize_senders=True`) each personal-chat message runs as its
sender's own user in the AgentOS user directory, under the AgentOS authorization
in effect when the message arrives. Before anything else, the interface asks Teams
for the sender's account in that chat (`GET /v3/conversations/{id}/members/{id}`)
and binds it to the message: the account id and object id must match the activity,
and the account's tenant decides whether the sender is a member or an outsider. A
sender Teams cannot vouch for is not run. Group chats and channels still get the
"personal chats only" reply, with no check.

- **Identity.** A sender runs as `<tenant-id>:<object-id>`. With
  `resolve_user_identity=True`, a member of your tenant runs as their user principal
  name (UPN) instead, so a sign-in on the web whose token carries the same UPN in its
  user id claim (`sub` by default) is the same user. Guests and users of other
  tenants keep `<tenant-id>:<object-id>`. The model is told the Teams ids, never the
  principal.
- **`users=`** maps `"<tenant-id>:<object-id>"` to a principal you choose. A mapped
  sender is not created in the directory and runs with the roles that principal holds.
- **`default_role=`** is the role of an unmapped sender who holds none.
- **Members and outsiders.** A member has the Teams role `user` in the configured
  tenant. Anyone else (a guest, another tenant's user) is created disabled on their
  first message and runs only once an admin enables them. Messages from bots are
  never run.
- Roles and the disabled switch are read on every message, so a revoked role stops
  the next message. The Teams account is cached for 10 minutes per chat (4,096
  entries per interface, in memory).

What an unmapped sender meets depends on what the AgentOS has configured:

| AgentOS | Members | Outsiders |
|---|---|---|
| `user_directory` and `authorization` | created on first message; disabled switch and roles checked | need an enabled user |
| `user_directory` only | created on first message; disabled switch checked | need an enabled user |
| `authorization` only | roles checked; no user is stored | refused |
| neither | run | refused |

If the user directory cannot be reached, an outsider is refused, and a member is
refused only when the directory fails closed (`UserDirectory(fail_closed=True)`, its
default).

**Refusals** come before any typing indicator and never name an account, role or
error: the bot replies with the reason, such as "Your account on this AgentOS is
disabled. Ask your admin to enable it."

**Without credentials** (the bypass mode under [Webhook Security](#webhook-security))
Teams cannot be asked who a sender is: the check is skipped with one warning at
startup. With credentials it always runs. `users=` and `default_role=` need the
check; with `authorize_senders=False` they raise `ValueError`.

Remote entities are checked here as well; the remote AgentOS then authorizes the
run with its own credentials. The interface logs no principal, UPN, account id or
message text. The AgentOS authorization decision log (`decision_log=True`, at INFO)
prints the principal of a decision made from that principal's stored roles; turn
it off where that is not acceptable.

## Proactive Alerts

A prior personal-chat message and an entity with a local session store are
required: the personal chat's conversation reference is saved on that session.
Code with a reference to the `MSTeams` instance can then send an alert without
an inbound message:

```python
# user_id is the run's user_id: "<tenant-id>:<object-id>" by default (see below)
# Inside a coroutine (scheduled job, background task, another handler)
await teams.asend_alert(
    user_id="00000000-0000-0000-0000-000000000000", text="Analysis complete."
)

# From a synchronous script
teams.send_alert(
    user_id="00000000-0000-0000-0000-000000000000", text="Analysis complete."
)
```

`user_id` is the run's `user_id`: the Entra `aadObjectId`, or the Teams user ID
when Teams sends none (see below). Both return `True` on delivery and `False`
when no saved personal chat is found among the user's 250 newest sessions, or
when the entity has no session store. Other failures raise `MSTeamsAlertError`
(from `agno.os.interfaces.msteams`); its `maybe_delivered` is `True` when the
alert may already be in the chat and must not be sent again. Blank text raises
`ValueError`, and `send_alert` raises `RuntimeError` inside a running event
loop; await `asend_alert` there instead.

### Finding a Recipient's `user_id`

`proactive_alert.py` reads the target from `ALERT_USER_ID`. With app credentials
it is the sender's principal (`<tenant-id>:<object-id>` by default, see [Sender
Authorization](#sender-authorization)):

1. Start `proactive_alert.py` and send the bot one personal-chat message.
2. Read the sender's `user_id` from the example's database:

   ```bash
   sqlite3 tmp/msteams_alerts.db \
     "SELECT user_id FROM agno_sessions
      WHERE session_id LIKE 'msteams:%'
      ORDER BY updated_at DESC LIMIT 1;"
   ```

3. Export it and restart the example:

   ```bash
   export ALERT_USER_ID="<user-id-from-the-query-above>"
   .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py
   ```

Each example writes its own database, so a conversation reference saved while
`basic.py` was running is not visible to `proactive_alert.py`.

## Media

Pasted images and uploaded files are downloaded and passed to the entity, up to
`max_file_size` (default 1 GB) each. A file over the cap gets "That file is too
large for me to read (limit: 1 GB)...", and any other unreadable file gets "I
couldn't read that file...". If the message also had text, the entity still
answers it, and its input starts with `[Skipped files: ...]`. Archives and HTML
files are skipped. The model provider may impose a lower upload limit.

Only HTTPS attachment URLs are downloaded, and the bot token is sent only to the
activity's own service URL. There is no private-network filtering.

Images the run produced are sent with the reply: PNG, JPEG and single-frame GIF
up to 1 MB and 1024 px a side inline, `https` image URLs as links, at most ten
per message. Other images are left out and the reply ends with "[Some images
could not be shown]". An image file path is read only for a local Agent; Teams
and Workflows should return image bytes or an `https` URL. After a streamed
reply, the images follow in one message. Audio, video and files the run produced
are not sent.

Approvals for paused runs are not supported. A paused run gets an
approval-unavailable notice, and a failed or cancelled run gets a generic error
notice.

## Webhook Security

Incoming POST requests are validated as Bot Framework JWTs: the token's
signature, audience, issuer, and expiry are checked before the body is read, and
a request that fails gets HTTP 403. A body that is not a JSON object gets HTTP
400. The token's service URL must then match the activity's, and the activity
must come from the `msteams` channel and the configured tenant; otherwise the
request gets HTTP 403. Teams routes authenticate themselves and are therefore
outside AgentOS's central authorization middleware.

Delivery is best effort: a redelivered activity is dropped within one process,
and accepted work runs in a background task that can be lost at shutdown.

For a local Bot Framework Emulator with no credentials only, the library
supports:

```bash
export MICROSOFT_APP_SKIP_JWT_VALIDATION=true
```

It applies only when neither `MICROSOFT_APP_ID` nor `MICROSOFT_APP_PASSWORD` is
set, so it cannot weaken a configured bot. Never use that bypass in production.

## Remote Entities

Remote agents, teams and workflows can reply, but their `RemoteDb` is not local
session storage: `/new` answers "Starting a new conversation isn't available for
this bot." and alerts return `False`.

## Multiple Bots

`multiple_bots.py` requires two app registrations:

```bash
export BASIC_MICROSOFT_APP_ID="..."
export BASIC_MICROSOFT_APP_PASSWORD="..."
export BASIC_MICROSOFT_APP_TENANT_ID="..."

export RESEARCH_MICROSOFT_APP_ID="..."
export RESEARCH_MICROSOFT_APP_PASSWORD="..."
export RESEARCH_MICROSOFT_APP_TENANT_ID="..."
```

Each bot's messaging endpoint points to its matching prefix:

- `https://your-public-domain/basic/messages`
- `https://your-public-domain/research/messages`

Each bot has its own entity ID and session history.

## Test Scope

Unit tests under `libs/agno/tests/unit/os/interfaces/test_msteams_*.py` cover
JWT validation, the webhook router, helper behavior, streaming, and alerts. They
run offline. `TEST_LOG.md` records what each example was run against.
