# Microsoft Teams

The `MSTeams` interface connects an Agent, Team, or Workflow to the
Microsoft Bot Framework. It verifies the inbound Bot Framework JWT, maps Teams
users to AgentOS users and sessions, downloads inbound attachments, and returns
text through the same channel. These examples focus on behavior that is
specific to Teams rather than repeating generic Agent, Team, or Workflow
patterns.

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One persistent Agent on the default `/msteams` interface |
| `proactive_alert.py` | Push a message to a user's personal chat with `asend_alert` or its blocking `send_alert` wrapper |
| `team.py` | Route requests to a specialist Team |
| `workflow.py` | Run a research-then-writing Workflow |
| `reasoning_agent.py` | Show the agent's reasoning steps (ReasoningTools) before the final reply |
| `multiple_bots.py` | Two app registrations with per-bot credentials and prefixes |
| `authorize_senders.py` | Run each Teams sender as their own AgentOS user, with a default role and a `users=` mapping |

## Install

The interface needs Python 3.11 or newer. Replies go out through the Microsoft
Teams Python SDK (`microsoft-teams-apps`), and inbound JWT validation uses
`pyjwt[crypto]`. Install the optional extra:

```bash
uv pip install "agno[msteams]"
```

On Python 3.9 and 3.10 the extra still installs, but importing the interface
raises an `ImportError` that names the required version.

### `.env` files

Importing the interface imports the Teams SDK, which loads the nearest `.env`
file, searched from the working directory, into `os.environ`. Variables already
set are not overridden. To turn this off, set `PYTHON_DOTENV_DISABLED=1` in the
process environment itself, not in `.env`; python-dotenv 1.2.0 or newer honors it.

## Prerequisites

All examples require an Azure Bot registration, a single-tenant Microsoft Entra ID
application, and a public HTTPS endpoint that the Bot Connector can reach.

| Variable | Purpose |
|---|---|
| `MICROSOFT_APP_ID` | Bot Framework application id; optional only in the credential-free bypass mode below |
| `MICROSOFT_APP_PASSWORD` | Client secret for the Bot Framework application; optional under the same mode |
| `MICROSOFT_APP_TENANT_ID` | Your organization's Entra tenant id (required for a single-tenant bot) |
| `OPENAI_API_KEY` | Model calls in all examples |

The interface signs in with a client secret. Managed identity is planned for a
follow-up: Microsoft's Teams documentation calls the `UserAssignedMSI` bot type
legacy and recommends a Single Tenant bot (what this interface uses) with the
managed identity added as a federated identity credential.

## Configure Microsoft

1. In the Azure Portal create an **Azure Bot** resource. The portal creates a
   single-tenant app registration. Copy the **App tenant ID** for the token endpoint.
2. Copy the **Microsoft App ID** from the bot's **Configuration** page.
3. Create a client secret: **Configuration → Manage Password**, which opens the
   app registration's **Certificates & secrets**, then **New client secret**.

   > Copy the **Value** column, not **Secret ID**. Both are shown once, side by
   > side, and only the Value works. A Secret ID is a 36-character guid; a Value
   > is around 40 characters and usually contains a `~`. The Value is masked
   > permanently as soon as you navigate away, so copy it before doing anything
   > else. Sending the wrong one fails as
   > `AADSTS7000215: Invalid client secret provided`, and only on the *outbound*
   > leg -- inbound messages still arrive and are processed, which makes it look
   > like a delivery problem rather than a credential one.

4. Set the **Messaging endpoint** to
   `https://your-public-domain/msteams/messages`.
5. Under **Channels**, add the **Microsoft Teams** channel.
6. Start the example and expose port 7777 through an HTTPS tunnel or a
   deployment. The endpoint must be reachable when Teams delivers the first
   message.

```bash
export MICROSOFT_APP_ID="..."
export MICROSOFT_APP_PASSWORD="..."       # the secret Value, not the Secret ID
export MICROSOFT_APP_TENANT_ID="..."       # required
export OPENAI_API_KEY="..."

.venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py
```

Verify the credentials before sending a message. This is the same client-credentials
exchange the interface makes for every outbound reply:

```bash
curl -s -o /dev/null -w "%{http_code}\n" \
  -X POST "https://login.microsoftonline.com/$MICROSOFT_APP_TENANT_ID/oauth2/v2.0/token" \
  -d "grant_type=client_credentials" \
  -d "client_id=$MICROSOFT_APP_ID" \
  -d "client_secret=$MICROSOFT_APP_PASSWORD" \
  -d "scope=https://api.botframework.com/.default"
```

`200` means replies will send. `401` means the secret or the tenant is wrong; drop
the `-o /dev/null` to read Microsoft's error, which names the field.

The server must be running and publicly reachable when the first Teams message
is sent, because the Bot Connector times out around fifteen seconds.

## Installing the Bot in Teams

**For a personal chat**, no app package is needed. Once the Teams channel is
connected, open the bot directly:

```text
https://teams.microsoft.com/l/chat/0/0?users=28:<your-app-id>
```

That is the same link the channel's **Open in Teams** action produces.

**The bot works in personal chats only for now.** Agno stores each session for
one user, so a group chat or channel thread shared by several people would lose
or mix their history. In a group chat or channel the bot answers "I only work in
personal chats for now. Please message me directly." and runs nothing, until
Agno supports explicit session sharing.

**For personal-chat file uploads**, upload an app package: a `manifest.json` with
`supportsFiles: true` on the bot entry and `scopes` of `personal`, plus a 192x192
colour icon and a 32x32 transparent outline icon, zipped with all three at the
root, under **Apps → Manage your apps → Upload an app**. Attach a file directly
from your device, and use an entity with a model that supports that file type.
The manifest's `id` and the bot's `botId` are independent values. Set `botId` to
the app id; give `id` a fresh guid. Reusing the app id for both is refused with
"the app's external ID is already being used" whenever a catalogue entry already
holds it.

To list `/new` in the chat's command menu, add a `commandLists` entry to the same
bot entry. Teams sends a command's title as the message text, so the title is
`/new`:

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

## Sessions and Commands

Each personal chat has the session key `msteams:<entity_id>:<conversation.id>`,
and each run passes the sender's `user_id`: with app credentials, the checked
sender's principal (`<tenant-id>:<object-id>` by default, see
[Sender Authorization](#sender-authorization)); without them, the Entra
`aadObjectId` when available, or the Teams user ID otherwise. Every run also gives
the model the sender's display name, Teams user ID (the `aadObjectId`, never the
principal) and conversation ID (as dependencies in the run context), so it knows
who is speaking and can tag them.

`/new` starts a fresh session for that chat; the previous one is kept. Without a
local session store it answers "Starting a new conversation isn't available for
this bot." and logs why. Each
message uses the newest session of the chat by creation time. On stores whose
`get_sessions` takes `filter_expr` (SQLite, Postgres, MySQL, Mongo, SingleStore)
that is one read of the chat's own sessions; other stores page through the
user's sessions. Reset IDs append 13-digit milliseconds and four random hex
characters to the base key.

Like Slack, a bot mention that opens or closes the message is removed (with a
comma or colon after an opening one); one inside a sentence keeps the bot's
name, so "hey @Bot add a task" reaches the agent as "hey Bot add a task". Other
people's mentions appear as `@Name`. In replies, Teams tags exact names of the
sender and people mentioned in the incoming activity. Ambiguous names and
mentions inside links, URLs, email addresses, or code stay plain. An addressed
command such as `@bot /new` works too. A bot-only mention gets a greeting without
invoking the entity.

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

A prior **personal-chat message** and an entity with a supported local session
store are required. Only personal chats save the `serviceUrl`, `conversation.id`,
and bot `recipient` on the run's session (`session_data.msteams_conversation_ref`).
Code with a reference to the `MSTeams` instance can send an alert without an
inbound message:

```python
# user_id is the run's user_id: "<tenant-id>:<object-id>" by default (see "Finding a Recipient's user_id" below)
# Inside a coroutine (scheduled job, background task, another handler)
await teams.asend_alert(user_id="00000000-0000-0000-0000-000000000000", text="Analysis complete.")

# From a synchronous script / simple scheduler
teams.send_alert(user_id="00000000-0000-0000-0000-000000000000", text="Analysis complete.")
```

Delivery checks the user's newest Teams sessions of this entity first and stops
at the first saved reference or after five pages of 50. On stores without
`filter_expr` (see Sessions) the window counts every session of the user, such
as API runs; if the reference falls outside it, send a message in the personal
chat. `/new` does not remove an earlier reference. `send_alert` raises `RuntimeError` in a running event loop;
await `asend_alert` there instead.

Both return `True` on delivery and `False` when no saved personal chat is found:
the entity has no supported store, or the bounded lookup finds no personal-chat
reference. Logs distinguish no sessions (a wrong ID and no chat history look the
same) from sessions found without a usable reference. Every other failure raises
`MSTeamsAlertError` (from `agno.os.interfaces.msteams`), with the cause chained:
its `maybe_delivered` is `True` after a timeout or a Teams server error, when the
alert may already be in the chat and must not be sent again, and `False` when it
surely did not arrive (a failed session lookup, a refused or never-connected
request, a failed bot token), so sending again is safe. An alert long enough to be
sent in parts reports any failure as maybe delivered, since an earlier part may
already be in the chat. Blank text raises
`ValueError("text must not be blank")` before any session lookup. Conversation-reference saving is best effort: a failed save does not
prevent the reply, and a later personal message tries to save the reference again.
Call it from scheduled jobs, background tasks, or other request handlers.
`proactive_alert.py` schedules an async alert during AgentOS startup and cancels
it on shutdown.

### Finding a Recipient's `user_id`

`proactive_alert.py` reads the target `user_id` from the `ALERT_USER_ID`
environment variable. The value is whatever the interface used as the run's
`user_id`: with app credentials, the sender's principal (`<tenant-id>:<object-id>`
by default, see [Sender Authorization](#sender-authorization)); without them, the
Microsoft Entra `aadObjectId` when Teams supplies it and the Teams `from.id`
otherwise:

1. Start `basic.py` (or any bot backed by the same database).
2. Ask the target user to send one **personal-chat** message to the bot from Teams.
3. Read the identifier out of that example's session database. Each example
   writes its own: `basic.py` uses `tmp/teams_basic.db`, `proactive_alert.py`
   uses `tmp/teams_alerts.db`. Query the one the bot you messaged was running.

   ```bash
   sqlite3 tmp/teams_basic.db \
     "SELECT user_id FROM agno_sessions
      WHERE session_id LIKE 'msteams:%'
      ORDER BY updated_at DESC LIMIT 1;"
   ```

4. Export that value and start `proactive_alert.py`:

   ```bash
   export ALERT_USER_ID="<full-user-id-from-the-query-above>"
   .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/proactive_alert.py
   ```

   The two examples register different agent ids against different databases, so
   a reference stored while `basic.py` was running is not visible here. Message
   the bot personally once with `proactive_alert.py` running before expecting a delivery.

The demo waits on `False` so a new personal message can make a reference
available. On `MSTeamsAlertError` it stops either way, printing whether the alert
may have been delivered, without logging the recipient or exception details.

## Webhook Security

Incoming POST requests are validated as Bot Framework JWTs. The interface
fetches Microsoft's JWKS from
`https://login.botframework.com/v1/.well-known/openidconfiguration`, caches
keys using PyJWT's `PyJWKClient`, and verifies signature, audience, issuer and
expiration (with 300 seconds of leeway) before the request body is read: a
request without a valid token gets HTTP 403 whatever its body. Then a body that
is not a JSON object gets HTTP 400, and the token must match the activity: the
strict `serviceurl` match, and signing-key endorsements checked against the
activity's `channelId` when both are present. Teams routes authenticate themselves and are therefore outside
AgentOS's central authorization middleware.

After JWT validation, the webhook accepts only the `msteams` channel and requires
`channelData.tenant.id` to match the configured tenant. Web Chat, Direct Line,
and missing or mismatched tenants receive HTTP 403 before dispatch. Set Teams
admin and Azure permissions to control who can reach the bot in that tenant.

The Teams interface never logs message text, but Agno core logs run content at
debug level. Enable debug logging only where that is acceptable. Teams failure
logs (all starting `MSTeams:`) use safe diagnostics only: the exception type, HTTP
method and status, Teams' error code when it is a plain code (for example
`code=ContentStreamNotAllowed`), and for an unexpected error the file and line
where it was raised. A run that did not complete logs its Agno run id and status,
and for a streamed agent or team run its error type; the run id leads to the run's
record and names no person or chat.
URLs, user and conversation IDs, response bodies and exception messages are never
logged. From the first Teams call on, the interface also silences the `httpx`,
`httpx2` and Teams SDK loggers while it talks to Teams, since their debug and error
records can carry URLs, IDs, message text and tracebacks; model providers' own
`httpx` logs are left alone. If the host
configures an OpenTelemetry tracer provider, the Teams SDK's spans record the
service URL, conversation and activity IDs, and exception text.

To try the interface locally without an Azure bot registration (for example
with the Bot Framework Emulator and no credentials), the library supports:

```bash
export MICROSOFT_APP_SKIP_JWT_VALIDATION=true
```

The bypass applies **only when neither credential is configured**. With an app id
set there is a real audience to verify against, so the flag is ignored and inbound
activities are validated as usual — the variable cannot downgrade a configured
deployment, and setting one credential without the other is refused at startup.
In credential-free bypass mode, both JWT and channel/tenant checks are skipped.
Replies in this mode are posted without an `Authorization` header and without
fetching a bot token. Tenant id is not required. Use this only against a local
emulator; live Teams delivery in bypass mode has not been verified.

## Attachments and Limitations

In `basic.py`, paste an image or attach a PDF from your device in a personal
chat and ask for a summary. Enable `supportsFiles: true` in the app manifest
for personal-chat uploads. The bot replies with text.

Inbound images and supported documents are downloaded with a 1 GB cap
(`max_file_size`, default `1_073_741_824` bytes). A file over the cap gets "That
file is too large for me to read (limit: 1 GB)…"; any other skipped file gets
"I couldn't read that file…". If you also sent text, the bot still answers it,
and, like Slack, the model's input starts with `[Skipped files: …]` so it never
answers as if it had read them. Archives and HTML downloads are skipped. For a generic binary
download (`application/octet-stream` or `binary/octet-stream`), Teams file
metadata and the filename help identify the type. PDFs must start with `%PDF-`.
For pasted images with no concrete declared image type, the interface checks the
bytes, then the download's image type. If neither identifies an image, it skips it.
There is no aggregate attachment-size cap across a message. The model provider
may impose a lower upload limit.

The bot token is only attached to `contentUrl` requests under the activity's
verified `serviceUrl`: HTTPS, the same host and port, and a path under the
service URL's path, as the Teams SDK checks. Pre-authorized `content.downloadUrl` links never receive it.
Images hosted elsewhere may therefore be skipped; verify with your Teams setup.
Only HTTPS attachment URLs are downloaded, including after redirects. Other
schemes are reported as unreadable. Cross-origin redirects drop `Authorization`.
There is no private-network blocking or DNS/IP filtering; HTTPS alone is not an
SSRF boundary.

Replies from an agent or team stream into one message as they are generated, at
most one update a second, and a short status such as `Running search_web` shows
until the first words arrive. The message is then finished with the full reply.
Text written after a tool runs starts a new paragraph. Teams shows no status once
a reply has text, so while a later tool runs the typing indicator shows instead.
A run that writes nothing after a status ends with the generic error notice,
never with the status as its answer. A workflow streams only its running step's
name as the status (its agents' own text and tools stay hidden) and sends its
result once at the end, in the same message.
A streamed reply tags the sender as `<at>Name</at>` text with its mention entity
on the finished message; a name still being written is held back until it ends.
An agent or team with `post_hooks` (output guardrails are post-hooks) does not
stream: hooks run after the last word, so a streamed reply would show what they
mask or reject; the reply is sent once, already rewritten.
Streamed text is sent as `extendedmarkdown`, so headings render while it streams;
a line's hard break is added when the line ends, so streamed text never changes.
If Teams does not confirm a message's first update (a timeout, a server error, or
a success without the message's ID), the whole reply is sent once as an ordinary
message, and the unconfirmed update may still show its first words above it. If
Teams stops taking updates later, the message is finished with the full reply
when Teams accepts that, and if Teams refuses the final request the message is
edited in place; otherwise the rest follows in ordinary messages marked
_(continued)_. A streamed message waits at most 10 seconds in total on Teams'
throttling before its remaining text is sent that way. When Teams ends a stream at its ten-minute limit, the message is
edited in place with the text so far and the reply continues below.
A reply longer than one message, or still streaming after nine minutes (Teams
ends a stream at ten), continues in a new message marked _(continued)_. A status
shown before any text, such as a tool still running at nine minutes, stays as
that status in its own message. Set `MSTeams(streaming=False)` to send the reply
only at the end. Remote entities and `show_reasoning=True` always send at the end. HITL approval is not
supported yet. A paused run produces an approval-unavailable notice.

Images the run produced (`response.images`) are sent with the reply: PNG, JPEG and
single-frame GIF up to 1 MB and 1024 px a side inline, `https` image URLs as links,
at most ten per message. A workflow's output images that were inputs to the run are
not sent back. Other images are left out and the reply ends with "[Some images
could not be shown]". An image file path is read only for a local Agent, off the
event loop and no further than the size limit. A Team's member or a Workflow's step
may be remote, so Teams and Workflows should return image bytes or an `https` URL;
their file paths are not opened. A streamed reply, a Workflow's included, ends
first and its images follow in one message in the same thread. Audio, video and
files the run produced are not sent. A failed or cancelled run produces a generic error
notice; a streamed run keeps the text it wrote before either notice. Replies sent
at the end and reasoning use bold text for Markdown ATX headings; a streamed
reply keeps them as headings. Long replies are sent in
order as parts of at most 80,000 bytes of UTF-16 text, preferring line breaks.
Markdown hard breaks preserve line breaks in plain paragraphs. This bounds text
per part, not the serialized JSON payload, and does not make delivery atomic:
an earlier part can succeed before a later part fails.

## Delivery and Resource Ownership

Duplicate detection is per-process and per mounted interface, after authorization
and before dispatch. The tracker remembers each `(conversation.id, activity.id)`
pair for 600 seconds, with at most 4,096 entries. Activities missing either ID
are not deduplicated. Capacity eviction can admit an earlier retry; a retry
reaching another worker or replica can run again.

Every Connector request whose connection fails before it reaches Teams
(connect errors and timeouts) is sent again once, including typing indicators
and a stream's first update; a connection lost after sending is not, since Teams
cannot detect a duplicate. Typing indicators are otherwise attempted once. Other
Connector activity POSTs retry HTTP 429 and 412 up to three times per request. Streamed updates are paced to one
request a second per message, retries included, and follow the same 429 and 412
rule; other streaming errors are not retried. Proactive alerts also retry 502
and 504; this can rarely deliver a duplicate if the first request reached Teams.
The wait follows `Retry-After` (seconds or HTTP-date); a requested wait above
30 seconds stops retries. Without a valid header, waits are 1, 2, and 4 seconds
with jitter. Other server errors, read timeouts, and connections lost after
sending are not retried. If the final reply surely did not arrive (Teams refused
it, the connection never opened, or the bot token failed), the bot attempts one
notice without retrying: “Sorry, I couldn't deliver my reply. Please ask again.”
After a timeout or a Teams server error the reply may already be in the chat, so
only a log line follows. It never replays parts already sent, and model errors
still get the existing error reply.

Accepted work runs in-process in a background task and can be lost at shutdown.
Overlapping runs in a chat are allowed. An in-flight run stays on its old
session when `/new` is received.
This is best-effort delivery, not durable or exactly-once execution.

Each Connector post creates and closes its own Teams SDK client, and a streamed
reply shares one client across its messages until the reply ends. Attachment
downloads and the bot-token request each use their own `httpx.AsyncClient`. Bot
tokens are cached per interface configuration, and concurrent cache misses in one
event loop wait for a single token request. There is no shared HTTP client or
`aclose()` lifecycle hook.
Synchronous session DB operations are offloaded from the event loop.

## Remote Entities

Remote agents, teams and workflows can provide ordinary replies. Their `RemoteDb`
is not local session storage: the interface performs no local-session lookup or
conversation-reference save for them. `/new` answers "Starting a new
conversation isn't available for this bot." (as it does for a local entity
without a database) and logs that it needs a local session store; alerts return
`False`.

## Multiple Bots

`multiple_bots.py` requires two app registrations and these six variables:
`BASIC_MICROSOFT_APP_ID`, `BASIC_MICROSOFT_APP_PASSWORD`,
`BASIC_MICROSOFT_APP_TENANT_ID`, `RESEARCH_MICROSOFT_APP_ID`,
`RESEARCH_MICROSOFT_APP_PASSWORD`, and `RESEARCH_MICROSOFT_APP_TENANT_ID`.
Set their messaging endpoints to `/basic/messages` and `/research/messages`
respectively on your public HTTPS host. Status routes are `/basic/status` and
`/research/status`. Each bot has its own entity id and session history.

## Test Scope

Unit tests under `libs/agno/tests/unit/os/interfaces/test_msteams_*.py` cover JWT
validation, helper behavior, and `asend_alert` / `send_alert` semantics. They run
offline. `TEST_LOG.md` records what each example was run against.
