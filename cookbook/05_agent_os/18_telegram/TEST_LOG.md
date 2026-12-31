# Test Log: 18_telegram

## 28 December 2026 · Webhook verification

Used local ASGI requests, synthetic tokens and the Telegram extra. All three factories rejected development mode and missing webhook secrets. No message, media or model requests.

### basic.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/18_telegram/basic.py`

**Result:** The status route returned 200. A missing or incorrect secret returned 403. The server ignored a verified update without a message.

---

### media.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/18_telegram/media.py`

**Result:** The same checks passed on /telegram with an ElevenLabs client fixture. Startup also rejected a missing bot token.

---

### multiple_instances.py

**Status:** PASS (offline)

**Description:** `cookbook/05_agent_os/18_telegram/multiple_instances.py`

**Result:** Both /assistant and /research handled the status and verification checks. Reusing a bot token stopped startup.

---

Tested on 2026-07-24 against Agno source commit
`a7ffb023da5f99a1c43fe28a181e379d855831ba`.

The construction smoke used sentinel-only credentials and loaded Agno from
this worktree through
`PYTHONPATH=/Users/ab/code/worktrees/agno-agent-os-rewrite/libs/agno`.
It did not contact Telegram, OpenAI, Google, or ElevenLabs.

### basic.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructed the SQLite-backed Telegram AgentOS app with
sentinel `TELEGRAM_TOKEN` and `OPENAI_API_KEY` values, entered its ASGI
lifespan, and checked the standard and interface-owned read-only routes.

**Result:** `GET /health` returned `ok`; `GET /config` returned OS
`telegram-basic-os`, Agent `telegram-assistant`, and Telegram interface route
`/telegram`; `GET /telegram/status` returned `available`; OpenAPI exposed
`POST /telegram/webhook`.

---

### media.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructed the Gemini, DALL-E, and ElevenLabs media Agent
with sentinel `TELEGRAM_TOKEN`, `GOOGLE_API_KEY`, `OPENAI_API_KEY`, and
`ELEVEN_LABS_API_KEY` values, then entered its ASGI lifespan and checked its
read-only routes.

**Result:** `GET /health` returned `ok`; `GET /config` returned OS
`telegram-media-os`, Agent `telegram-media-agent`, and Telegram interface route
`/telegram`; `GET /telegram/status` returned `available`; OpenAPI exposed
`POST /telegram/webhook`.

---

### multiple_instances.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Constructed both Telegram interfaces with distinct sentinel
`ASSISTANT_TELEGRAM_TOKEN` and `RESEARCH_TELEGRAM_TOKEN` values plus a
sentinel `OPENAI_API_KEY`, entered the shared ASGI lifespan, and checked each
mount independently.

**Result:** `GET /health` returned `ok`; `GET /config` returned OS
`telegram-multiple-os`, Agents `telegram-concise-assistant` and
`telegram-web-researcher`, and interface routes `/assistant` and `/research`.
Both `GET /assistant/status` and `GET /research/status` returned `available`.
OpenAPI exposed `POST /assistant/webhook` and `POST /research/webhook`.

---

## Validation

- All three examples passed construction, lifespan, health, configuration, and
  interface-status checks with worktree-pinned source.
- Recursive pattern validation checked exactly 3 Python files with 0
  violations.
- Targeted Ruff format and check passed.
- Python compilation, exact inventory, README link parity, retained-source,
  stale-surface, Unicode/emoji, status-mode, and `git diff --check` gates
  passed.
- Live webhook delivery, Telegram command registration, model inference, and
  media transfer require real provider credentials plus a public HTTPS
  callback and were not claimed by this smoke test.

## Offline verification, 2026-12-24

Used the demo interpreter. The development environment lacked the Telegram SDK.

### media.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/18_telegram/media.py`

**Description:** Loaded the Telegram interface and media tool definitions with synthetic credentials and a stand-in ElevenLabs client. Checked /telegram/status and sent empty webhook fixtures.

**Result:** The server rejected a missing webhook secret with 403 and ignored a verified empty update. Only image, speech and sound effect tools were enabled. No files, messages or media were sent or generated.

---

## 2026-12-25 · Offline verification

Both Python environments used this branch, synthetic credentials and temporary SQLite storage. For each file below, imported the app, intercepted its standalone launch at `127.0.0.1:7777` and exercised the webhook in process. No network traffic or real messages. The dispatch fixtures replaced the entity run and outgoing SDK calls. The development interpreter used a cached pyTelegramBotAPI 4.38.0. Invalid webhook secrets returned 403, duplicate updates were ignored, and both scripts refused missing secrets and development mode. The Telegram API, command registration and model output were not tested live.

### basic.py

**Status:** PASS (offline)

**Description:** A private message started the assistant. A plain group message was ignored. A mention and reply reached the same forum topic session.

### multiple_instances.py

**Status:** PASS (offline)

**Description:** The same update ID was accepted once on each prefix. Calls used distinct bot tokens and agent-specific sessions. A mention and reply shared a topic session on each path.
