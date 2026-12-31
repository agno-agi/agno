# Microsoft Teams

The `MSTeams` interface connects an Agent, Team, or Workflow to Microsoft Teams
personal chats, group chats, and channels through the Bot Framework. It verifies
each inbound request, maps Teams users to AgentOS users and sessions, reads
pasted images and uploaded files, and replies in the same chat. These examples
focus on behavior that is specific to Teams rather than repeating generic Agent,
Team, or Workflow patterns.

## Install

The interface needs Python 3.11 or newer. Replies go out through the Microsoft
Teams Python SDK (`microsoft-teams-apps`). Install the optional extra:

```bash
uv pip install -e "libs/agno[os,sqlite,msteams]" openai ddgs
```

On Python 3.9 and 3.10 the extra still installs, but importing the interface
raises an `ImportError` that names the required version.

Importing the Teams SDK loads the nearest `.env` file into the environment
without overriding variables already set. Set `PYTHON_DOTENV_DISABLED=1` in the
process environment to turn this off (needs python-dotenv 1.2 or newer).

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One persistent Agent on the default `/msteams` interface |
| `team.py` | Route requests to a specialist Team |
| `workflow.py` | Run a research-then-writing Workflow |
| `reasoning_agent.py` | Show the Agent's reasoning steps before the final reply |
| `multiple_bots.py` | Two app registrations with per-bot credentials and prefixes |
| `authorize_senders.py` | Run each Teams sender as their own AgentOS user (their UPN), under the user directory and authorization |

## Check the route locally

From the repository root, use sample credentials for one process. Run this
on loopback without a public proxy. You do not need a model key for this check.

```bash
PYTHON_DOTENV_DISABLED=1 MICROSOFT_APP_ID=local-bot \
MICROSOFT_APP_PASSWORD=local-only MICROSOFT_APP_TENANT_ID=local-tenant \
python cookbook/05_agent_os/33_msteams/basic.py
```

In another terminal, check that the interface is available.

```bash
curl -sS http://127.0.0.1:7777/msteams/status
```

Look for `{"status":"available"}`. This checks the local route only. Stop the
server with Ctrl+C before configuring the bot for real messages.

## Prerequisites

Live messaging needs a Teams bot with three values, plus a public HTTPS address
that Teams can reach:

| Variable | Purpose |
|---|---|
| `MICROSOFT_APP_ID` | The bot's Microsoft App ID (its Entra application ID) |
| `MICROSOFT_APP_PASSWORD` | A client secret of that application |
| `MICROSOFT_APP_TENANT_ID` | Your organization's Entra tenant ID |
| `OPENAI_API_KEY` | Model calls in all examples |

## Create the Bot

There are two ways to create the bot. Both give the same three values, and the
interface works the same with either.

| | Option A: Azure Portal | Option B: Teams Developer Portal |
|---|---|---|
| Azure subscription | Required | Not required |
| Bot resource | Azure Bot | Teams-managed bot |
| Microsoft Teams channel | Added by you | Included |

Either way, the bot signs in with a **client secret**; managed identity is not
supported yet. Teams delivers messages to an **HTTPS endpoint**; socket mode is
not supported.

### Option A: Azure Portal

1. In the [Azure portal](https://portal.azure.com/), select **Create a
   resource**, search for `bot`, select the **Azure Bot** card, then
   **Create**. Under **Microsoft App ID**, choose **Single Tenant** as the type
   of app and create a new app ID. Select **Review + create**, then **Create**.
2. Open the bot. Under **Channels**, add the **Microsoft Teams** channel.
3. On the bot's **Configuration** page, copy the **Microsoft App ID** and the
   **App Tenant ID**.
4. Select **Manage Password** next to the Microsoft App ID, which opens the
   app's **Certificates & secrets**, then **New client secret**. Copy its
   **Value**.
5. On the same **Configuration** page, set the **Messaging endpoint** to
   `https://your-public-domain/msteams/messages` and save. You can do this once
   the server is reachable (see [Finish the Setup](#finish-the-setup)).

### Option B: Teams Developer Portal

1. In the [Teams Developer Portal](https://dev.teams.microsoft.com/), select
   **Tools**, then **Bot management**, then **+ New Bot**. Enter a name and
   select **Add**.
2. Open the bot and select **Configure**. Under **Delivery method**, keep
   **HTTPS endpoint**, enter `https://your-public-domain/msteams/messages` as
   the messaging endpoint, and select **Save**.
3. The bot's ID in **Bot management** is its Microsoft App ID. Create a client
   secret for the bot, on its page in the Developer Portal or in its app
   registration in the [Microsoft Entra admin
   center](https://entra.microsoft.com/), and copy its **Value**. Copy your
   organization's tenant ID from the Microsoft Entra admin center.

### Finish the Setup

1. In the Microsoft Entra admin center, open the bot's app registration and
   check **Supported account types**. It should read **My organization only**
   or **Single tenant only**; if it allows other organizations, change it in
   the app registration. The Developer Portal creates bots that allow any
   organization, and the **Single Tenant** bot type in Azure does not by itself
   restrict this. Either way, the interface accepts messages only from
   `MICROSOFT_APP_TENANT_ID`; a single-tenant registration also keeps the bot
   from being installed in other organizations.

   > Copy the secret's **Value** column, not **Secret ID**. Only the Value
   > works, and it is masked as soon as you navigate away. Sending the Secret
   > ID fails as `AADSTS7000215: Invalid client secret provided`, and only on
   > the outbound leg: inbound messages still arrive, which makes it look like
   > a delivery problem rather than a credential one.

2. Set the variables:

   ```bash
   export MICROSOFT_APP_ID="..."
   export MICROSOFT_APP_PASSWORD="..."       # the secret Value, not the Secret ID
   export MICROSOFT_APP_TENANT_ID="..."
   export OPENAI_API_KEY="..."
   ```

3. Start the example and forward only `POST /msteams/messages` through an HTTPS
   proxy to `127.0.0.1:7777`. For two bots use their respective paths under
   [Multiple Bots](#multiple-bots). Keep all other routes private. Point the
   messaging endpoint at the matching public URL
   (Option A step 5, Option B step 2). The endpoint must be reachable when
   Teams delivers the first message, because the Bot Connector times out after
   about fifteen seconds.

## Install the Bot in Teams

Once the bot can receive Teams messages (Option A: with the Microsoft Teams
channel added), open a personal chat with the bot:

```text
https://teams.microsoft.com/l/chat/0/0?users=28:<your-app-id>
```

For an Azure Bot, that is the same link the Microsoft Teams channel's **Open
in Teams** action produces.

To use the bot in group chats and channels, or to upload files, upload an app
package under **Apps > Manage your apps > Upload an app**: a `manifest.json`
whose bot entry has `scopes` of `personal`, `groupChat`, and `team` and
`supportsFiles: true`, plus a 192x192 color icon and a 32x32 transparent outline
icon, zipped with all three at the root. Then add the app to a group chat or a
team. Set the bot entry's `botId` to the app ID and give the manifest's `id` a
fresh GUID; reusing the app ID for both is refused with "the app's external ID
is already being used".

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
python cookbook/05_agent_os/33_msteams/basic.py
python cookbook/05_agent_os/33_msteams/team.py
python cookbook/05_agent_os/33_msteams/workflow.py
python cookbook/05_agent_os/33_msteams/reasoning_agent.py
python cookbook/05_agent_os/33_msteams/multiple_bots.py
```

Run one example at a time from the repository root. The five basic, reasoning, team, workflow and multiple-bot examples use
an `app()` factory and listen on `127.0.0.1:7777`. Use dedicated test
accounts and synthetic messages. Messages may reach external services and
incur charges. Local SQLite files in `tmp/` persist after shutdown. Send
`/new` to start another session. Disconnect the webhook, close the proxy
and stop the server with Ctrl+C.

## Sessions and Commands

Like Slack, each conversation becomes one AgentOS session, keyed
`msteams:<entity_id>:<conversation.id>`: a personal chat, a group chat, or a
channel thread (Teams puts the thread's root message in a channel's
`conversation.id`, so each thread is its own session). Each run passes the
sender's `user_id`: with app credentials, the checked sender's principal
(`<tenant-id>:<object-id>` by default, see [Sender
Authorization](#sender-authorization)); without them, or with
`authorize_senders=False`, the Entra `aadObjectId` when available, or the Teams
user ID otherwise. The model also receives the sender's display name, Teams user
ID (the `aadObjectId`, never the principal), and conversation ID, so it knows who
is speaking.

Without the resource-specific permission to read all messages, Teams delivers
group chat and channel messages to the bot only when they @mention it.

In a channel thread or group chat everyone shares one session, which belongs to
the person who wrote first. Until Agno supports shared sessions
([agno-agi/agno#10952](https://github.com/agno-agi/agno/issues/10952)), that
person's runs see the thread's earlier turns, everyone's included, up to the
entity's history settings, while everyone else's runs see none, not even their
own, as in Slack.

`/new` in a personal chat starts a fresh session with a suffixed key; the
previous one is kept. An entity without a local session store answers "Starting
a new conversation isn't available for this bot." In a channel `/new` answers
"Start a new thread to begin a fresh conversation.", and in a group chat
"Starting a new conversation isn't available in group chats."; neither changes
the session.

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

Use Python 3.11 or newer with the three `MICROSOFT_APP_*` credentials above and `OPENAI_API_KEY`. Set `JWT_VERIFICATION_KEY` to your AgentOS public key (RS256) or a private random local secret of at least 32 bytes (HS256). Keep Bot Framework JWT validation enabled. This example refuses the bypass setting below.

```bash
uv pip install -e "libs/agno[os,msteams]" openai
python cookbook/05_agent_os/33_msteams/authorize_senders.py
```

Run from the repository root in an active environment. The server uses port 7777 and persists directory entries and sessions in `tmp/teams_senders.db`. Forward only `POST /msteams/messages` from the bot. Send a personal message as a test member, disable that user in the directory and check the next message is refused. Model requests can incur charges. Stop the server with Ctrl+C.

By default (`authorize_senders=True`) each message, in a personal chat, a group
chat or a channel, runs as its sender's own user in the AgentOS user directory, under the AgentOS authorization
in effect when the message arrives. Before anything else, the interface asks Teams
for the sender's account in that chat or channel (`GET /v3/conversations/{id}/members/{id}`)
and binds it to the message: the account id and object id must match the activity,
and the account's tenant decides whether the sender is a member or an outsider. A
sender Teams cannot vouch for is not run.

- **Identity.** A sender runs as `<tenant-id>:<object-id>`. With
  `resolve_user_identity=True`, a member of your tenant runs as their user principal
  name (UPN) instead, so a sign-in on the web whose token carries the same UPN in its
  user id claim (`sub` by default) is the same user. Guests and users of other
  tenants keep `<tenant-id>:<object-id>`. Choose before the first message: a sender
  whose id changes becomes a new user, with the default role and without the old
  user's roles, disabled switch or history. The model is told the Teams ids, never
  the principal.
- **Members and outsiders.** A member has the Teams role `user` in the configured
  tenant. Anyone else (a guest, another tenant's user) is created disabled on their
  first message and runs only once an admin enables them. Messages from bots are
  never run.
- **Roles.** A member created on their first message gets the directory's default
  role (`UserDirectory(default_role=...)`), as on a first sign-in. Under
  authorization, a sender whose roles do not cover the agent, team or workflow is
  refused.
- Roles and the disabled switch are read on every message, so a revoked role stops
  the next message. The Teams account is cached for 10 minutes per chat or channel (4,096
  entries per interface, in memory).

What a sender meets depends on what the AgentOS has configured:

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
disabled. Ask your admin to enable it." In a group chat or channel the reason is
sent as a targeted message that only the sender sees. If Teams does not accept it,
the bot replies in the conversation with "I can't run this for you. Ask your admin
for access."

**Without credentials** (the bypass mode under [Webhook Security](#webhook-security))
Teams cannot be asked who a sender is: the check is skipped with one warning at
startup. With credentials it runs unless `authorize_senders=False`.

Remote entities are checked here as well; the remote AgentOS then authorizes the
run with its own credentials. The interface logs no principal, UPN, account id or
message text. The AgentOS authorization decision log (`decision_log=True`, at INFO)
prints the principal of a decision made from that principal's stored roles; turn
it off where that is not acceptable.

## Media

Pasted images and uploaded files are downloaded and passed to the entity, up to
`max_file_size` (default 1 GB) each. A file over the cap gets "That file is too
large for me to read (limit: 1 GB)...", a ZIP or other archive gets "I can't
read ZIP or other archive files. Please send the files inside instead.", and any
other unreadable file gets "I couldn't read that file...". If the message also
had text or a readable file, the entity still answers it, and its input starts
with `[Skipped files: ...]`. HTML files are skipped. The model provider may
impose a lower upload limit.

Teams gives bots no file content in group chats and channels, so a file attached
there gets "I can't read files attached in channels or group chats. Please
attach the file from your device in a private chat with me, or paste the text
here." Pasted images there are read as in a personal chat.

Only HTTPS attachment URLs are downloaded, and the bot token is sent only to the
activity's own service URL. There is no private-network filtering.

Approvals for paused runs and media in replies are not supported. A paused run
gets an approval-unavailable notice, and a failed or cancelled run gets a
generic error notice.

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

Leave `MICROSOFT_APP_SKIP_JWT_VALIDATION` unset. These examples require
credentials even when that library setting is enabled.

## Remote Entities

Remote agents, teams and workflows can reply, but their `RemoteDb` is not local
session storage: `/new` answers "Starting a new conversation isn't available for
this bot."

## Multiple Bots

`multiple_bots.py` requires two distinct application IDs. Create each one with either option in
[Create the Bot](#create-the-bot); the two can use different options:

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
JWT validation, the webhook router, helper behavior, and streaming. They run
offline. `TEST_LOG.md` records what each example was run against.
