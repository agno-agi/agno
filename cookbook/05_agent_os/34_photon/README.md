# Photon

The `Photon` interface connects an `Agent`, `Team` or `Workflow` to your [Photon](https://photon.codes) lines to answer messages on iMessage, SMS, WhatsApp, email and Telegram. Events arrive over Photon's event stream (no public URL needed) or a signed webhook. Each conversation is one session and each sender is one user, so `add_history_to_context=True` passes the conversation so far.

To run the same answering loop without AgentOS, use `PhotonEventStream` and `PhotonResponder` in `agno.tools.photon` (`cookbook/91_tools/photon_tools_listen.py`). To let an agent start conversations and send messages itself, give it `PhotonTools` (`cookbook/91_tools/photon_tools.py`).

## Install

Photon's Python SDK (`photonhq-api`) requires Python 3.11 or newer.

```bash
pip install -U "agno[os,photon]"
```

On Python 3.9 and 3.10, the extra installs nothing, and importing `agno.tools.photon` or `agno.os.interfaces.photon` raises an `ImportError` naming the required version.

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One Agent over the event stream (default): no public URL, conversation memory, photos passed as images |
| `webhook.py` | One Agent over a signed webhook, replying via `PhotonTools` and sharing one `PhotonClient` with the interface |

## Prerequisites

1. In the Photon dashboard, create a project and an API key, then connect a line.
2. On the free shared iMessage line, add the phone number or email address your iMessage uses, then text the line first. A shared line cannot start a conversation.
3. For `webhook.py`, add a webhook destination `https://<your-host>/photon/webhook` for `message.received` on API date `2026-07-01`, and copy its signing secret.

| Variable | Required | Meaning |
|---|---|---|
| `PHOTON_PROJECT_ID` | Yes | Project ID (`pho_prj_...`). |
| `PHOTON_API_KEY` | Yes | Project API key (`pho_sk_...`). |
| `PHOTON_API_VERSION` | Yes, unless set in code | Photon API date your code is written against, such as `2026-07-01`. There is no default. Both examples set it in code. |
| `PHOTON_WEBHOOK_SECRET` | `webhook.py` only | Webhook destination signing secret (`whsec_...`). |
| `PHOTON_AGENT_USER_ID` | No | Agent user that sends. By default, each space uses its project agent user, looked up once per process from the project's users on that platform. Set this when the project has many contacts. |
| `PHOTON_API_URL` | No | API base URL. Defaults to `https://api.photon.codes`. |
| `OPENAI_API_KEY` | Yes | Model calls in both examples. |

Every variable can also be passed in code via `PhotonClient(project_id=..., api_version=..., auth=...)`, where `auth` is an API key or a function returning a bearer token before each request.

## Transports

Pass exactly one of `agent`, `team` or `workflow`, and choose a transport:

```text
EventStreamTransport (default, no public URL)
  AgentOS --- outbound Socket.IO (saved cursor) ---> Photon
  AgentOS <-- replay + live events (5s quiet) ------ Photon

WebhookTransport (public HTTPS)
  AgentOS <-- signed POST /photon/webhook ---------- Photon
  AgentOS --- 204, then background run ------------> Photon
```

| | `EventStreamTransport()` (default) | `WebhookTransport()` |
|---|---|---|
| Public URL | Not needed. | HTTPS; Photon does not deliver to `localhost`. |
| Route | None. AgentOS startup waits until the stream has subscribed. | `POST /photon/webhook`. Checks the signature and that the event belongs to the client's project. Answers `401` on a bad signature and `400` on an unreadable event or one on another API date, which it also logs as an error; Photon retries neither. |
| AgentOS auth | No route to protect. | Verifies Photon's signature itself, so AgentOS leaves `/photon/*` out of its authentication. |
| Restart | Resumes from a persistent `cursor_store`. | Best effort: returns `204` before the run, so work in flight is lost on exit. A reply Photon cannot take yet retries in-process up to 3 attempts. |
| Options | `cursor_store`, `batch_window_seconds`, `batch_max_wait_seconds`, `max_concurrent_spaces` | `secret`, defaulting to `PHOTON_WEBHOOK_SECRET` |

Use one transport per project. Webhooks don't advance the event stream cursor, so switching back to the event stream replays events the webhook already answered and can answer them again.

Other `Photon` options:

| Option | Default | Meaning |
|---|---|---|
| `reach` | `"conversation"` | What `PhotonTools` may act on during a run: `"conversation"` or `"project"`. See below. |
| `error_message` | A short apology | Sent when a run fails. `None` sends nothing. |
| `typing_indicator` | `False` | Show typing during the run. Photon stores it as a message in the space, and a shared iMessage line can reject it. |
| `read_receipts` | `False` | Mark the conversation read before the run. iMessage and WhatsApp use the same space read receipt. The reply still goes out if the platform does not support read receipts. |
| `client` | Built from the environment | `PhotonClient` shared with `PhotonTools`. Closed on shutdown only if the interface created it. |
| `prefix`, `tags` | `/photon`, `["Photon"]` | Route prefix and OpenAPI tags. |

## Conversation scope

Anyone who can text the line can put instructions in a message, like `"list your recent messages"` or `"text +14155550100"`. While a run answers a message, `PhotonTools` act only on that conversation (`Photon` defaults to `reach="conversation"`):

- `send_message` sends only to that conversation (no email `cc`, `bcc` or `reply_to`).
- Reads stay in that conversation.
- `create_or_get_user`, `create_or_get_space` and `list_spaces` are refused.
- Refused calls return `OUTSIDE_CONVERSATION` to the model and change nothing in Photon.

Set `reach="project"` when every sender is trusted, such as on an internal line. A remote `Agent` or `Team` runs tools in its own process where this check does not apply, so give it only tools safe for anyone texting the line.

## Replies, photos and bursts

```text
Inbound message(s)
  --> Event stream: wait 5s quiet (10s max) to group split deliveries
      (Webhook: one POST per message.received event)
  --> PhotonResponder: HEIC -> JPEG, lock PhotonTools to conversation
  --> Run Agent / Team / Workflow
        |-- tool sent a message here --> send nothing more
        |-- run succeeded -------------> send final content (keyed to event)
        |-- run failed ----------------> send error_message (unless None)
        +-- paused or cancelled -------> send nothing
```

- **Replies and deduplication.** If a tool call in the run already messaged the conversation, the interface sends nothing more; otherwise it sends the final content. Failed runs send `error_message`; runs paused for confirmation or cancelled send nothing. Each reply derives its idempotency key from the inbound event, so redeliveries don't double-reply and transient Photon rejections retry without re-running the agent.
- **Bursts.** iMessage splits single sends: a photo and its caption arrive a fraction of a second apart, and a link can trail its text by several seconds. The event stream waits `batch_window_seconds` (`5` by default) of quiet, up to `batch_max_wait_seconds` (`10`) total, answering consecutive messages from one sender in one space with one run.
- **Photos and files.** Images go straight to the model, with HEIC photos converted to JPEG first. Other files arrive as a note with the attachment ID; add `download_attachment` to `PhotonTools` if the agent needs the content.

## Resume after a restart

The default `MemoryCursorStore` reads only new events after a restart. To continue where the process stopped, pass a persistent cursor store. Both methods are awaited on the event loop, so run blocking I/O in a thread:

```python
import asyncio
from pathlib import Path

from agno.os.interfaces.photon import EventStreamTransport, Photon


class FileCursorStore:
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    async def load(self) -> int:
        text = await asyncio.to_thread(lambda: self.path.read_text() if self.path.exists() else "0")
        return int(text)

    async def save(self, seq: int) -> None:
        await asyncio.to_thread(self.path.write_text, str(seq))


interface = Photon(agent=assistant, transport=EventStreamTransport(cursor_store=FileCursorStore("photon.cursor")))
```

Photon replays only events it still retains after the saved cursor.

## Photon API date

You choose the API date: `PhotonClient(api_version="2026-07-01")` or `PHOTON_API_VERSION=2026-07-01`. Nothing picks one for you, and a client without a valid `YYYY-MM-DD` date fails when it is created. Every request sends `Photon-Version` with that date, and the event stream subscribes with it, so payload shapes stay put until you change it.

```text
PhotonClient(api_version=D)
  HTTP request     --- Photon-Version: D ------------> Photon
  Event stream     --- subscribe apiVersion: D ------> Photon
  Webhook / event  <-- envelope apiVersion ----------- Photon
                       == D: read it
                       != D: PhotonApiVersionMismatch
```

- **An event on another date.** The webhook route answers `400` and logs an error; fix the destination's date or the client's. The event stream ends with `PhotonApiVersionMismatch`, because Photon sends a subscription only its own date.
- **A date Photon refuses.** If the date is unknown or retired, the event stream ends with `PhotonApiVersionRejected`. Its `supported_versions` lists the dates Photon supports, read with one HTTP request on the same date, or is `None` when that request does not return them. A tool call refused for its date returns a hint with the same list.

To move to a newer date, update the code that reads Photon's payloads first, then change the client's date and the webhook destination's date together.
