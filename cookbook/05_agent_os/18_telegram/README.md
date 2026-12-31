# Telegram

The `Telegram` interface connects an Agent, Team, or Workflow to Telegram's
Bot API through a webhook. This lesson focuses on the channel-specific
behavior: default-on streaming, group mention filtering, inbound and outbound
media, bot commands, quoted replies, and prefix routing for multiple bots.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Serve one persistent assistant with streaming and group mention filtering. |
| `media.py` | Receive multimodal messages and return generated images and audio. |
| `multiple_instances.py` | Mount two independently credentialed Telegram bots on separate prefixes. |

## Prerequisites

For the two text examples, use an active virtual environment and install the dependencies.

```bash
uv pip install -U "agno[os,sqlite,telegram]" openai ddgs
```

The Telegram interface requires the `agno[telegram]` extra. Its `telebot`
import is supplied by the `pyTelegramBotAPI` package.

| File | Environment variables |
|---|---|
| `basic.py` | `TELEGRAM_TOKEN`, `OPENAI_API_KEY` |
| `media.py` | `TELEGRAM_TOKEN`, `GOOGLE_API_KEY`, `OPENAI_API_KEY`, `ELEVEN_LABS_API_KEY` |
| `multiple_instances.py` | `ASSISTANT_TELEGRAM_TOKEN`, `RESEARCH_TELEGRAM_TOKEN`, `OPENAI_API_KEY` |

Set a private `TELEGRAM_WEBHOOK_SECRET_TOKEN` and register the same value
as the webhook's `secret_token`. Keep `APP_ENV` unset or set it to production.
All three servers stop at startup if this secret is missing or if
development mode would skip verification. Each server posts real replies,
registers commands and may incur model charges. Use sample data. Text
sessions persist in `tmp/telegram_basic.db` or `tmp/telegram_multiple.db`.
The research bot can send queries to a web search provider.

The media example also needs the
`agno[google,elevenlabs]` extras and `openai`. Messages and media can reach
external providers, incur charges and persist in `tmp/telegram_media.db`.
Use a dedicated test bot and sample content.

## Create and Connect a Bot

Create a bot with `@BotFather`, copy its token, and export it:

```bash
export TELEGRAM_TOKEN="your-bot-token"
export OPENAI_API_KEY="your-openai-key"
export TELEGRAM_WEBHOOK_SECRET_TOKEN="$(openssl rand -hex 32)"
```

Start the basic server:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/18_telegram/basic.py
```

Before connecting Telegram, check the server from another terminal.

```bash
curl -fsS http://127.0.0.1:7777/telegram/status
curl -i -X POST http://127.0.0.1:7777/telegram/webhook -H 'Content-Type: application/json' -d '{}'
```

Expect 200 for status and 403 for the unsigned request. Neither command sends a chat message.

Forward only `/telegram/webhook` to port 7777 through a public HTTPS proxy.
Set `PUBLIC_URL` to its origin. In another terminal with the same credentials,
register the callback. This replaces the test bot's current webhook.

```bash
curl -X POST "https://api.telegram.org/bot${TELEGRAM_TOKEN}/setWebhook" \
  --data-urlencode "url=$PUBLIC_URL/telegram/webhook" \
  --data-urlencode "secret_token=$TELEGRAM_WEBHOOK_SECRET_TOKEN"
```

The default interface mounts:

| Operation | Route |
|---|---|
| Status | `GET /telegram/status` |
| Incoming updates | `POST /telegram/webhook` |

AgentOS also exposes `GET /health` and `GET /config` on the same server.

## Run

Start one standalone example at a time:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/18_telegram/basic.py
.venvs/demo/bin/python cookbook/05_agent_os/18_telegram/media.py
.venvs/demo/bin/python cookbook/05_agent_os/18_telegram/multiple_instances.py
```

Each file listens on `127.0.0.1:7777`. Share only the webhook paths.
Send “My project is Cedar” in a direct chat. Ask for the name in a second
message. Send `/new` and repeat the question to compare sessions.
When finished, remove the test webhook from each bot, close the HTTPS
proxy and stop the server with Ctrl+C. Local data remains in `tmp/`.

## Streaming and Group Chats

`streaming=True` is the interface default. Telegram progressively edits the
reply while the Agent runs, so a separate streaming example would only repeat
the basic configuration.

In direct messages, the bot processes normal messages. In groups,
`reply_to_mentions_only=True` means it responds only when mentioned or when a
user replies to one of its messages. `reply_to_bot_messages=True` enables the
reply case. Telegram's BotFather privacy setting still determines which group
messages Telegram delivers to the bot.

## Commands and Quoted Responses

The interface provides `/start`, `/help`, and `/new`. `/new` starts a fresh
session while preserving older sessions and therefore requires the Agent,
Team, or Workflow to have a database.

`commands` accepts menu entries such as:

```python
commands=[
    {"command": "start", "description": "Start the bot"},
    {"command": "help", "description": "Show help"},
    {"command": "new", "description": "Start a new conversation"},
]
```

With `register_commands=True`, which is the default, the menu is registered
lazily when the first message is processed. That operation contacts
Telegram's API and is not performed by construction smoke tests.

Set `quoted_responses=True` to reply directly to the incoming message in
private chats. Group responses already quote the triggering message.

Conversation sessions are scoped as
`tg:{entity_id}:{chat_id}`. Supergroup reply threads and forum topics append
the `message_thread_id`.

## Media

The interface downloads photos, static stickers, voice notes, audio, videos,
video notes, animations, and documents and passes them to the served entity as
Agno media objects. Telegram bot downloads are limited to 20 MB by this
interface.

Images, audio, video, and files returned by the Agent are sent back to the
chat automatically. `media.py` uses Gemini for inbound understanding,
OpenAI for image generation, and ElevenLabs for speech and sound effects.
Try a sample photo and ask for a description. Stop the server with Ctrl+C
when finished and remove the test webhook if you no longer need it.

## Multiple Bots and Prefixes

Telegram stores one webhook URL per bot. For `multiple_instances.py`,
forward only the two webhook paths below and register each bot separately.

```bash
curl -X POST \
  "https://api.telegram.org/bot${ASSISTANT_TELEGRAM_TOKEN}/setWebhook" \
  --data-urlencode "url=$PUBLIC_URL/assistant/webhook" \
  --data-urlencode "secret_token=$TELEGRAM_WEBHOOK_SECRET_TOKEN"

curl -X POST \
  "https://api.telegram.org/bot${RESEARCH_TELEGRAM_TOKEN}/setWebhook" \
  --data-urlencode "url=$PUBLIC_URL/research/webhook" \
  --data-urlencode "secret_token=$TELEGRAM_WEBHOOK_SECRET_TOKEN"
```

The mounted routes are:

| Bot | Status | Webhook |
|---|---|---|
| Assistant | `GET /assistant/status` | `POST /assistant/webhook` |
| Research | `GET /research/status` | `POST /research/webhook` |

Use distinct bot tokens. Ask each bot the same question to compare the
concise reply with the research answer. The bots have separate session IDs
and update histories. Both paths use the same `TELEGRAM_WEBHOOK_SECRET_TOKEN`.
Anyone with that secret can submit updates to either path. Use separate
processes and different webhook secrets for different trust boundaries.
