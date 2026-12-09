# Microsoft Teams

The `MSTeams` interface connects an Agent, Team, or Workflow to the
Microsoft Bot Framework. It verifies the inbound Bot Framework JWT, maps Teams
users to AgentOS users and sessions, downloads inbound attachments, and returns
text and supported generated images through the same channel. These examples focus on behavior that is
specific to Teams rather than repeating generic Agent, Team, or Workflow
patterns.

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One persistent Agent on the default `/msteams` interface |
| `authorize_senders.py` | Teams sender identities, a member role, and an explicit mapping |
| `proactive_alert.py` | Push a message to a user's personal chat with `asend_alert` or its blocking `send_alert` wrapper |
| `team.py` | Route requests to a specialist Team |
| `workflow.py` | Run a research-then-writing Workflow |
| `reasoning_agent.py` | Send reasoning separately before the final response, with bold headings and italic body lines |
| `multiple_instances.py` | Two app registrations with per-instance credentials and prefixes |
| `media.py` | Analyze inbound images and documents; return text only |

## Install

Teams JWT validation depends on `pyjwt[crypto]`. Install the optional extra:

```bash
uv pip install "agno[msteams]"
```

## Prerequisites

All examples require an Azure Bot registration, a single-tenant Microsoft Entra ID
application, and a public HTTPS endpoint that the Bot Connector can reach.

| Variable | Purpose |
|---|---|
| `MICROSOFT_APP_ID` | Bot Framework application id; optional only in the credential-free bypass mode below |
| `MICROSOFT_APP_PASSWORD` | Client secret for the Bot Framework application; optional under the same mode |
| `MICROSOFT_APP_TENANT_ID` | Your organization's Entra tenant id (required for a single-tenant bot) |
| `OPENAI_API_KEY` | Model calls in all examples |

Managed Identity (`UserAssignedMSI`) is not supported: the interface authenticates
with a client secret.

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

python cookbook/05_agent_os/33_msteams/basic.py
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

That is the same link the channel's **Open in Teams** action produces, and it is
enough to exercise everything except channels and group chats.

**For channels and group chats**, upload an app package: a `manifest.json`
declaring `scopes` of `personal`, `team` and `groupChat`, plus a 192x192 colour
icon and a 32x32 transparent outline icon, zipped with all three at the root.
Upload it under **Apps → Manage your apps → Upload an app**.

The manifest's `id` and the bot's `botId` are independent values. Set `botId` to
the app id; give `id` a fresh guid. Reusing the app id for both is refused with
"the app's external ID is already being used" whenever a catalogue entry already
holds it.

**For personal-chat file uploads**, set `supportsFiles: true` on the bot entry
in the manifest. Attach a file directly from your device in a 1:1 chat, and use
an entity with a model that supports that file type. Traditional Teams bots
cannot receive file uploads in channels or group chats. If Teams only sends an
HTML attachment reference, the bot asks you to attach the file in a private
chat or paste the text. Inline images are handled separately.

## Endpoints

Every single-interface example uses the default prefix:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/msteams/status` | Reports interface availability |
| `POST` | `/msteams/messages` | Accepts signed Bot Framework activities |

The default prefix is `/msteams` (not `/teams`) because AgentOS already exposes
`/teams/*` for its multi-agent Team resource.

AgentOS also exposes `/health`, `/config`, and its normal REST surface.

## Sender Authorization

`authorize_senders=True` by default. A roster lookup binds the sender to the
activity. The default AgentOS user ID is `<tenant-id>:<object-id>`. Use
`users={"<tenant-id>:<object-id>": "operator@example.com"}` to map a sender.
Mapped users are checked as that principal with their own roles and disabled
status; they are never auto-provisioned.

`resolve_user_identity=True` uses the roster UPN for members of the configured
Entra tenant. A UPN can change or be reassigned to someone else. Keep the object-ID
default unless you need UPN linking and manage that risk. Guests and other outsiders
never use UPN linking; they need an enabled directory row or an explicit mapping.
If auto-provisioned, an outsider starts disabled.

| AgentOS configuration | Disabled switch | Run permissions | Unmapped members | Unmapped outsiders |
|---|---|---|---|---|
| Directory + authorization | Checked | Checked | Provisioned if auto-provisioning is on | Need an enabled row |
| Directory only | Checked | Not checked | Provisioned if auto-provisioning is on | Need an enabled row |
| Authorization only | Not checked | Checked | No directory row | Refused |
| Neither | Not checked | Not checked | Allowed | Refused |

With no assigned role, `default_role` or the provider's own default can still
allow the run. Roles and disabled status are checked on every message, even
when roster data is cached. Personal-chat refusals go to that chat. In groups
and channels, reasons go to a private chat for the checked sender if available;
otherwise the bot replies generically.

Run `authorize_senders.py` with the Teams/OpenAI environment above and a separate
`JWT_VERIFICATION_KEY` for AgentOS HTTP authorization. Replace the example mapping.
`authorize_senders=False` restores the former identity behavior with no roster
check or address recording. JWT verification and the mention gate still apply.
Use this setting for a credential-free emulator that cannot provide a Teams roster.

## Mentions and Thread Follow-ups

Personal chats do not require a mention. In groups and channels, unmentioned
messages do not start typing or runs. Bot senders are ignored. Set
`reply_to_thread_after_mention=True` to handle later human messages in a channel
thread where the bot was mentioned. Root posts and group chats still need a mention.
Follow-ups go through the same sender check.

Add this entry to `authorization.permissions.resourceSpecific` in the app
manifest, upload the updated app package, and grant consent when installing it
in the team:

```json
{"name": "ChannelMessage.Read.Group", "type": "Application"}
```

Without that permission, Teams does not deliver unmentioned channel messages.
Engaged threads expire 24 hours after the last mention, with up to 4,096 per mount.
After a restart, on another worker, or after eviction, mention the bot again.
Thread sessions stay per person until [Agno #10952](https://github.com/agno-agi/agno/pull/10952)
provides explicit session sharing.

## Sessions and Commands

Each user in each conversation starts on
`msteams:<entity_id>:<conversation.id>:<user_id>`, where `user_id` is the
resolved AgentOS principal. With sender authorization disabled, it is the Entra
`aadObjectId` when available or the channel-scoped ID otherwise. Channel thread
ids include `;messageid=<root>`, so threads are isolated too. Send `/new` to create
`<scope>:<ms13><hex4>` in that conversation only; the previous session is preserved.
The suffix begins with 13-digit, zero-padded milliseconds followed by four random
hex characters. Resets within one second sort by that millisecond prefix; resets
within the same millisecond still use the random suffix as their tie-break.
The bot's own mention is removed from the message; other mentions appear as
`@Name`. In replies, Teams tags exact names of the sender and people mentioned
in the incoming activity. Ambiguous names and mentions inside links, URLs,
email addresses, or code stay plain.
An addressed command such as `@bot /new` still resets the session. A bot-only
mention gets a greeting without invoking the entity if there are no attachments
other than a `text/html` copy of the message.
Lookup pages through sessions for that user and entity until it finds the latest
session in this conversation. If it finds none, it uses the base scope.

## Proactive Alerts

By default, an alert needs a saved **personal-chat reference**. A personal run
stores its Connector URL, conversation ID, bot account and, when checked, the
sender's tenant and object IDs in `session_data.msteams_conversation_ref`.
A checked run in any chat can also save an `msteams_address` for opening a chat.
These records contain addressing data, not credentials. Anyone who can read the
session through AgentOS APIs can see them. Alerts only use HTTPS records for the
configured bot:

```python
# Inside a coroutine (scheduled job, background task, another handler)
await teams.asend_alert(user_id="<tenant-id>:<object-id>", text="Analysis complete.")

# From a synchronous script / simple scheduler
teams.send_alert(user_id="<tenant-id>:<object-id>", text="Analysis complete.")
```

Delivery pages through sessions, 50 at a time, until it finds a personal-chat
reference or exhausts the user's sessions. With `create_chat=True` on either
method, a checked sender's saved address can open a personal chat when no
reference exists. The bot needs a personal installation for that sender. If the
Connector returns `403` when creating the chat or `403`/`404` when posting the
first message, the alert returns `False`. Bot token errors raise instead. The
reference is saved only after the first send succeeds. If saving fails, delivery
still returns `True`, but a later call might open the chat again. Alerts also work
after `/new`, before the next message saves a reference. `send_alert` raises
`RuntimeError` in a running event loop; await `asend_alert` there instead.

Both return `True` on delivery and `False` when the entity has no database, when
the session lookup fails, or when none of that user's sessions carries a
usable destination. Failing to deliver to a saved reference raises instead of
returning `False`.
Blank text raises `ValueError("text must not be blank")` before any session
lookup. Conversation-reference saving is best effort: a failed save does not
prevent the reply, and a later personal message tries to save the reference again.
Call it from scheduled jobs, background tasks, or other request handlers.
`proactive_alert.py` schedules an async alert during AgentOS startup and cancels
it on shutdown.

### Finding a Recipient's `user_id`

`proactive_alert.py` reads the target `user_id` from the `ALERT_USER_ID`
environment variable. The value is whatever the interface used as the run's
`user_id`, as described in [Sender Authorization](#sender-authorization):

1. Start `basic.py` (or any bot backed by the same database).
2. Ask the target user to send one **personal-chat** message to the bot from Teams.
3. Read the full identifier out of that example's session database. Each example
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
   python cookbook/05_agent_os/33_msteams/proactive_alert.py
   ```

   The two examples register different agent ids against different databases, so
   a reference stored while `basic.py` was running is not visible here. Message
   the bot personally once with `proactive_alert.py` running before expecting a delivery.

Proactive delivery only succeeds against a live conversation reference, and its
two failure modes want opposite handling. `False` means no reference is stored
yet — retryable, and the thing to wait for. A reference that exists but no longer
works is rejected by the Bot Connector, which surfaces as a raised
`httpx.HTTPError` rather than `False`; retrying that address is a loop that never
ends. The demo also stops on a transport or setup error. It prints a fixed
message without logging the recipient or exception details.

## Webhook Security

Incoming POST requests are validated as Bot Framework JWTs. The interface
fetches Microsoft's JWKS from
`https://login.botframework.com/v1/.well-known/openidconfiguration`, caches
keys using PyJWT's `PyJWKClient`, and verifies signature, audience, issuer,
expiration (with 300 seconds of leeway), and the strict `serviceurl` match.
Signing-key endorsements are checked against the activity's `channelId` when
both are present. Teams routes authenticate themselves and are therefore outside
AgentOS's central authorization middleware.

After JWT validation, the webhook accepts only the `msteams` channel and requires
`channelData.tenant.id` to match the configured tenant. Web Chat, Direct Line,
and missing or mismatched tenants receive HTTP 403 before dispatch. Teams admin
and Azure settings control installation and delivery; AgentOS sender admission
(below) is a separate per-user check.

The Teams interface never logs message text, but Agno core logs run content at
debug level. Enable debug logging only where that is acceptable. Teams failure
logs limit details to exception types and safe diagnostics such as HTTP status
and method. AgentOS authorization providers have their own logging configuration
and may record the principal.

For local development against the Bot Framework Emulator, the library
supports:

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

Inbound images and supported documents are downloaded with a 1 GB cap
(`max_file_size`, default `1_073_741_824` bytes). Downloads exceeding the cap are
skipped with a separate Teams notice. If you also sent text, the bot still
answers it. Archives and HTML downloads are skipped. For a generic binary
download (`application/octet-stream` or `binary/octet-stream`), Teams file
metadata and the filename help identify the type. PDFs must start with `%PDF-`.
For pasted images with no concrete declared image type, the interface checks the
bytes, then the download's image type. If neither identifies an image, it skips it.
There is no aggregate attachment-size cap across a message. The model provider
may impose a lower upload limit.

The bot token is only attached to `contentUrl` requests on the verified
`serviceUrl` host. Pre-authorized `content.downloadUrl` links never receive it.
Images hosted elsewhere may therefore be skipped; verify with your Teams setup.
Only HTTPS attachment URLs are downloaded, including after redirects. Other
schemes are reported as unreadable. Cross-origin redirects drop `Authorization`.
There is no private-network blocking or DNS/IP filtering; HTTPS alone is not an
SSRF boundary.

Replies from an agent or team stream into one message as they are generated, at
most one update a second, and a short status such as `Running search_web` shows
until the first words arrive. The message is then finished with the full reply.
A reply longer than one message, or still streaming after nine minutes (Teams
ends a stream at ten), continues in a new message marked _(continued)_. A status
shown before any text, such as a tool still running at nine minutes, stays as
that status in its own message. Set `MSTeams(streaming=False)` to send the reply
only at the end. Workflows, remote entities, `show_reasoning=True`, and replies
to a message that tags other people always send at the end, so the reply can tag
them too. A paused run produces an
approval-unavailable notice. A failed or cancelled run produces a generic error
notice; a streamed run keeps the text it wrote before either notice. Replies sent
at the end and reasoning use bold text for Markdown ATX headings; a streamed
reply keeps them as headings. Long replies are sent in
order as parts of at most 80,000 bytes of UTF-16 text, preferring line breaks.
Markdown hard breaks preserve line breaks in plain paragraphs. This bounds text
per part, not the serialized JSON payload, and does not make delivery atomic:
an earlier part can succeed before a later part fails.

Replies can include images produced by the run. PNG,
JPEG and single-frame GIF bytes may be inlined up to 1 MiB and 1,024 pixels on
each side. HTTPS image links are supported; local paths from remote entities are
never read. Unsupported images are skipped with a note, keeping the text.
For streamed replies, the bot sends images after the final text. Each reply part
allows at most 10 attachments and 80,000 UTF-16 bytes
of text plus link URLs. Inline data is not counted in that budget. Links that
would exceed the budget move to a later part; an oversized link is skipped with
a note.

## Delivery and Resource Ownership

Duplicate detection is per-process and per mounted interface, after authorization
and before dispatch. The tracker remembers each `(conversation.id, activity.id)`
pair for 600 seconds, with at most 4,096 entries. Activities missing either ID
are not deduplicated. Capacity eviction can admit an earlier retry; a retry
reaching another worker or replica can run again.

The bot sends each typing indicator once. Other Connector requests (activity
POSTs, member lookups and chat creation) retry only
HTTP 429 and 412, up to three times per request. The wait follows `Retry-After`
(seconds or HTTP-date); a requested wait above 30 seconds stops retries. Without
a valid header, waits are 1, 2, and 4 seconds with jitter. Server errors,
timeouts, and dropped connections are not retried. Multipart replies do not
restart from the first part when a later part is throttled. If the final reply
cannot be delivered, the bot attempts one non-retried notice: “Sorry, I couldn't
deliver my reply. Please ask again.” It never replays parts already sent, and
model errors still get the existing error reply.

Accepted work runs in-process in a background task and can be lost at shutdown.
Overlapping runs in a scope are allowed. An in-flight run finishes on its old
session when `/new` is received; subsequent messages select the reset session.
This is best-effort delivery, not durable or exactly-once execution.

Each HTTP operation creates and closes its own `httpx.AsyncClient` with a context
manager. Bot tokens are cached per interface configuration, but concurrent cache
misses can issue duplicate token requests. That trade-off is accepted: there is
no shared HTTP client, single-flight token refresh or `aclose()` lifecycle hook.
Synchronous session DB operations are offloaded from the event loop.

## Remote Entities

Remote agents, teams and workflows can provide ordinary replies. Their `RemoteDb`
is not local session storage: the interface performs no local-session lookup or
conversation-reference save for them, `/new` returns the storage-required
message, and alerts return `False`. A sender check is local admission;
the remote AgentOS uses its own HTTP credentials.

## Multiple Instances

`multiple_instances.py` requires two app registrations and these six variables:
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
