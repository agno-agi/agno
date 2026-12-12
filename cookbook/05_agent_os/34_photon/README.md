# Photon

The `Photon` interface answers the messages people send to your [Photon](https://photon.codes) lines over iMessage, SMS, WhatsApp, email and Telegram with an Agent, Team or Workflow. It receives events over Photon's event stream, which needs no public URL, or over a signed webhook. Each conversation is one session and each sender is one user, so `add_history_to_context=True` gives the agent the conversation so far.

The same answering loop works without AgentOS: `PhotonEventStream` and `PhotonResponder` in `agno.tools.photon`, shown in `cookbook/91_tools/photon_tools_listen.py`. `PhotonTools` lets an agent start conversations and send messages itself, shown in `cookbook/91_tools/photon_tools.py`.

## Install

The interface needs Python 3.11 or newer, because Photon's Python SDK (`photonhq-api`) does.

```bash
pip install -U "agno[os,photon]"
```

On Python 3.9 and 3.10 the extra installs nothing, and importing `agno.tools.photon` or `agno.os.interfaces.photon` raises an `ImportError` that names the required version.

## Files

| File | Demonstrates |
|---|---|
| `basic.py` | One Agent over the event stream (the default transport): no public URL, conversation memory, photos as images |
| `webhook.py` | One Agent over a signed webhook, replying with `PhotonTools` and sharing one `PhotonClient` with the interface |

## Prerequisites

Create a project and an API key in the Photon dashboard, then connect a line. On the free shared iMessage line, add the phone number or email address your iMessage uses, then text the line first: a shared line cannot start a conversation.

| Variable | Required | Meaning |
|---|---|---|
| `PHOTON_PROJECT_ID` | Yes | The project id, `pho_prj_...`. |
| `PHOTON_API_KEY` | Yes | A project API key, `pho_sk_...`. |
| `PHOTON_WEBHOOK_SECRET` | `webhook.py` only | The signing secret of the webhook destination, `whsec_...`. |
| `PHOTON_AGENT_USER_ID` | No | The agent user that sends. By default each space uses the project's agent user in that space, found by reading the project's users on that platform once per process. Set it when the project has many contacts. |
| `PHOTON_API_URL` | No | API base URL. Defaults to `https://api.photon.codes`. |
| `OPENAI_API_KEY` | Yes | Model calls in both examples. |

Every variable can also be passed in code: `PhotonClient(project_id=..., auth=...)`, where `auth` is an API key or a function that returns a bearer token before every request.

## Transports

Pass exactly one of `agent`, `team` or `workflow`, and one transport:

| | `EventStreamTransport()` (default) | `WebhookTransport()` |
|---|---|---|
| Public URL | Not needed. | HTTPS; Photon does not deliver to localhost. |
| Route | None. AgentOS startup waits until the stream has subscribed. | `POST /photon/webhook`, which checks the signature and that the event belongs to the client's project. It answers 401 to a bad signature and 400 to an event it cannot read; Photon retries neither. |
| AgentOS auth | Nothing to protect. | The route verifies Photon's signature itself, so AgentOS leaves `/photon/*` out of its own authentication. |
| Restart | Resumes from a persistent `cursor_store`. | Best effort: the route answers 204 before the run, so work in flight is lost if the process exits. A reply Photon cannot take yet is retried in the process, up to 3 attempts. |
| Options | `cursor_store`, `batch_window_seconds`, `batch_max_wait_seconds`, `max_concurrent_spaces` | `secret`, defaulting to `PHOTON_WEBHOOK_SECRET` |

For the webhook, add a destination `https://<your-host>/photon/webhook` for `message.received` in the dashboard and set its signing secret.

Use one transport per project. The webhook does not move the event stream's cursor, so a project that moves back to the event stream replays the events the webhook already answered, and they can be answered again.

Other options of `Photon`:

| Option | Default | Meaning |
|---|---|---|
| `reach` | `"conversation"` | What `PhotonTools` may act on during a run: the conversation being answered, or `"project"`. See below. |
| `error_message` | A short apology | Sent when a run fails. `None` sends nothing. |
| `typing_indicator` | `False` | Show a typing indicator during the run. Photon stores it as a message in the space, and a shared iMessage line can reject it. |
| `read_receipts` | `False` | Send a read receipt before the run. On iMessage it marks the whole conversation read; elsewhere it reads the latest message; Telegram has none. |
| `client` | Built from the environment | The `PhotonClient` to share with `PhotonTools`. The interface closes it on shutdown only if it created it. |
| `prefix`, `tags` | `/photon`, `["Photon"]` | Route prefix and OpenAPI tags. |

## What the agent can reach while it answers

Anyone who can text the line can write instructions into a message, such as "list your recent messages" or "text +14155550100". So while a run answers a message, `PhotonTools` act only on that conversation: `send_message` only sends there (no email `cc`, `bcc` or `reply_to`), reads stay in that conversation, and `create_or_get_user`, `create_or_get_space` and `list_spaces` are refused. A refused call returns the error code `OUTSIDE_CONVERSATION` to the model and changes nothing in Photon. When everyone who can message the line is trusted, such as an internal line, `reach="project"` lifts the limit. A remote Agent or Team runs its tools in its own process, where this limit does not apply, so give it only the tools it may use with anyone who writes to the line.

## Replies, photos and bursts

If a tool call in the run sent a message to the conversation, the interface sends nothing more; otherwise it sends the run's final content. A failed run sends `error_message`; a run paused for confirmation or cancelled sends nothing. Every reply carries an idempotency key derived from the event, so a redelivered event does not send the same reply twice, and a reply Photon rejects for a transient reason is sent again without running the agent again.

iMessage splits what a person sends into separate messages: a photo and its caption arrive a fraction of a second apart, and a link can reach the event stream several seconds after the text it was sent with. The event stream waits `batch_window_seconds` (5 by default) of quiet, at most `batch_max_wait_seconds` (10) in all, and answers consecutive messages from one sender in one space with one run. Images go to the model directly; HEIC photos are converted to JPEG first. Any other file reaches the model as a note with the attachment id; give the agent `download_attachment` if it needs the content.

## Resume after a restart

The default `MemoryCursorStore` starts again from new events after a restart. To resume where the process stopped, pass a store that persists the cursor. Both methods are awaited on the event loop, so do the I/O in a thread:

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

## Photon API version

Every request sends `Photon-Version: 2026-07-01`, and the event stream subscribes with the same version, so the shapes Agno reads do not change when the project's default version changes.
