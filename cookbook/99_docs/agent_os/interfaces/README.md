# Connect an interface to AgentOS

Try a market analyst over two protocols or connect a test chat. Chat replies are real and can include attachments. Use dedicated test accounts, keep the API private and forward only the required webhook paths. External services can incur charges.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## One agent, two protocols

[finance_agent.py](finance_agent.py) serves `market-analyst` with four Yahoo Finance tools. Use a fresh shell without AgentOS auth settings and keep both protocols on loopback. Set `OPENAI_API_KEY` for model requests. Card discovery and the status check need no model key. State lasts for the life of the process.

```bash
uv pip install -e "libs/agno[os,a2a,agui]" openai yfinance
python cookbook/99_docs/agent_os/interfaces/finance_agent.py
```

In another terminal, compare the [A2A](https://docs.agno.com/agent-os/usage/interfaces/a2a/agent-with-tools) discovery response with [AG-UI](https://docs.agno.com/agent-os/usage/interfaces/ag-ui/agent-with-tools) status.

```bash
curl -fsS http://127.0.0.1:7777/a2a/agents/market-analyst/.well-known/agent-card.json
curl -fsS http://127.0.0.1:7777/status
```

The card identifies the Market Analyst. A2A clients send requests to `/a2a/agents/market-analyst`. To watch AG-UI events, ask for a price.

```bash
curl -N http://127.0.0.1:7777/agui \
  -H 'Content-Type: application/json' \
  -d '{"threadId":"prices","runId":"quote-1","state":{},"messages":[{"id":"q1","role":"user","content":"Use the stock price tool to look up MSFT."}],"tools":[],"context":[],"forwardedProps":{}}'
```

Look for tool events followed by text and `RUN_FINISHED`. Try a new run ID and ask for company fundamentals. Market data may be delayed or missing.

## Connect an interface

Use dedicated test accounts. Keep the local API private. Forward only the
provider's webhook path. Model calls and provider operations can incur
charges. Chat bots send real messages. Use the [Slack](../../../05_agent_os/17_slack/),
[Telegram](../../../05_agent_os/18_telegram/) and [WhatsApp](../../../05_agent_os/19_whatsapp/)
setup instructions for credentials and callback paths.

```bash
uv pip install -e "libs/agno[os,openai,agui,slack,telegram,mcp]"
```

| Command | What to try |
| --- | --- |
| `python cookbook/99_docs/agent_os/interfaces/dashboard.py` | Ask what changed in the latest release via [AG-UI](../../../05_agent_os/16_agui/). Look for a `ReleasePublished` event with version 2.4 and the release summary. |
| `python cookbook/99_docs/agent_os/interfaces/support_interfaces.py` | With Slack configured, ask for help in a direct message and via AG-UI. Both routes use the agent listed at `/agents/support`. |
| `python cookbook/99_docs/agent_os/interfaces/telegram_bot.py` | Send `/start`, then a meeting note and a follow-up about its owner. Use `meetings.db` for this test chat only. |
| `python cookbook/99_docs/agent_os/interfaces/returns_bot.py` | Ask about returning an item. Supply a missing detail in a second message. Session history uses `returns.db`. |
| `python cookbook/99_docs/agent_os/interfaces/docs_search.py` | Startup connects to the Agno Docs MCP server. Ask `/agents/researcher/runs` how to include history. Check the `search_docs` call and its source. |

[Record GitHub issue openings](issues.py) with `GITHUB_WEBHOOK_SECRET` set to a fresh random value
and `GITHUB_REPOSITORY` set to `owner/repo`. This example needs no model key
or GitHub API token. It writes `service.db` and `deliveries.db`.

```bash
python cookbook/99_docs/agent_os/interfaces/issues.py
```

Configure a test repository's Issues webhook to send signed JSON to
`/github/events`. Redeliver an opening event, then compare with an edit.
Run `sqlite3 deliveries.db 'SELECT * FROM deliveries;'` to see one receipt
for the opening. Edits are ignored. See [the GitHub setup](../../../05_agent_os/32_github/)
for delivery and repository settings.

## Connect a test workspace

Use dedicated test accounts, sample messages and `OPENAI_API_KEY`. The bots
send real replies. Discord and Slack can expose messages and attachments to
the model. Keep sensitive content out of these channels.

- [Discord announcements](discord_announcements.py) uses `DISCORD_BOT_TOKEN`
  and saves sessions in `tmp/discord_announcements.db`. Follow the
  [Discord setup](https://docs.agno.com/agent-os/interfaces/discord/introduction).
  Limit the bot to a test channel, enable Message Content Intent and grant
  permission to create threads and post in them. The bot can respond without
  a mention. It runs as a standalone process.
- [Slack Assist](slack_assist.py) uses `SLACK_TOKEN` and `SLACK_SIGNING_SECRET`.
  Follow [Slack setup](https://docs.agno.com/agent-os/interfaces/slack/setup).
  Limit inbound access to the two Slack webhook paths. Questions can trigger
  a search on the Agno Docs MCP server. Sessions use `tmp/slack_assist.db`.
- [Slack approvals](slack_approval.py) uses those same Slack credentials and
  requires interactivity. Start it instead of Slack Assist. Ask it to send a
  sample email and compare **Deny** with **Approve**. Slack replies are real.
  Email delivery is simulated. Paused runs use `tmp/slack_approval.db`.

Run one command at a time after installing the dependencies.

```bash
uv pip install -e "libs/agno[os,slack,mcp]" openai discord.py
python cookbook/99_docs/agent_os/interfaces/discord_announcements.py
python cookbook/99_docs/agent_os/interfaces/slack_assist.py
python cookbook/99_docs/agent_os/interfaces/slack_approval.py
```

## Connect a test chat

Expose only the callback paths listed below through a public HTTPS proxy to the local server. Keep the rest of AgentOS private. With the server running, configure the callbacks for one test app, send the suggested prompt and check the reply. Afterward remove the test callbacks, close the proxy and stop the server. Use a private chat or a workspace containing only test data. Search and model tools can receive chat content.

### Slack

Follow [Slack setup](https://docs.agno.com/agent-os/interfaces/slack/setup). Use agent view and set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET` and `OPENAI_API_KEY`. Slack Bolt checks incoming signatures. Forward `/slack/events` and `/slack/interactions`. Subscribe to `message.im` and `app_mention`. Start with `app_mentions:read`, `chat:write`, `assistant:write` and `im:history`. Reinstall the app after changing scopes.

```bash
uv pip install -e "libs/agno[os,sqlite,slack]" openai ddgs
```

For [report comparisons](slack_finance.py), ask for a side-by-side summary of two public earnings releases. Check the source links, reporting periods and units. Try comparing different reporting periods.

```bash
python cookbook/99_docs/agent_os/interfaces/slack_finance.py
```

For [workspace research](slack_research.py), add `search:read.public`, `search:read.files`, `search:read.users`, `channels:history` and `users:read` for public test channels. Invite the bot to a sample channel. Ask “What did we decide about type hints and what does the Python documentation say?” Look for separate workspace and public sources. Try a topic with no Slack matches.

```bash
python cookbook/99_docs/agent_os/interfaces/slack_research.py
```

The two design examples need `files:read` and `files:write` for attachments and results. Use a public sample poster. Image generation is optional.

- [Design team](slack_media_team.py) routes the request. Ask “What stands out in this poster?” Then ask for public examples of high-contrast signage.
- [Design workflow](slack_media_workflow.py) always runs analysis and research in parallel before writing a brief. Ask “Suggest one change to improve legibility.” Compare the result with a text-only request.

```bash
python cookbook/99_docs/agent_os/interfaces/slack_media_team.py
```

```bash
python cookbook/99_docs/agent_os/interfaces/slack_media_workflow.py
```

### Telegram

The examples share a [settings check](_telegram.py). Keep it beside the scripts. They stop before opening the database if the token or webhook secret is missing or development mode is enabled.

Follow [Telegram setup](https://docs.agno.com/agent-os/interfaces/telegram/setup). Set `TELEGRAM_TOKEN`, `OPENAI_API_KEY` and a private `TELEGRAM_WEBHOOK_SECRET_TOKEN`. Leave `APP_ENV` unset because development mode skips verification. Forward `/telegram/webhook` and register it with that same `secret_token`. This replaces the test bot's current webhook. Check `GET /telegram/status` locally.

```bash
uv pip install -e "libs/agno[os,sqlite,telegram]" openai ddgs
```

- [Comparison agent](telegram_research.py) uses reasoning and DuckDuckGo search. Ask “Compare pip and uv for a small class.” Check the links and try a different constraint.
- [Research team](telegram_team.py) delegates to a researcher and a writer. Ask for a short explanation of tides, then request a simpler example.
- [Announcement workflow](telegram_draft.py) drafts and edits before posting one answer. Send “Book club, Friday at 4 pm, Room 2.” Check all the details and try changing the room.
- [Streaming workflow](telegram_streaming.py) reports progress as it researches and writes. Send a public topic and look for a three-point brief with sources. Compare the progress display with the announcement workflow.

```bash
python cookbook/99_docs/agent_os/interfaces/telegram_research.py
```

```bash
python cookbook/99_docs/agent_os/interfaces/telegram_team.py
```

```bash
python cookbook/99_docs/agent_os/interfaces/telegram_draft.py
```

```bash
python cookbook/99_docs/agent_os/interfaces/telegram_streaming.py
```

### WhatsApp

Follow [WhatsApp setup](https://docs.agno.com/agent-os/interfaces/whatsapp/setup). Set `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_APP_SECRET`. Leave `WHATSAPP_SKIP_SIGNATURE_VALIDATION` unset. Forward GET and POST on `/whatsapp/webhook`. Enter the same verification token in Meta, subscribe to `messages` and add your test recipient. Check `GET /whatsapp/status` locally.

[WhatsApp images](whatsapp_images.py) offers two backends. For Gemini set `GOOGLE_API_KEY`. For the OpenAI image tool set `OPENAI_API_KEY`. Only the chosen backend needs credentials.

```bash
uv pip install -e "libs/agno[os,sqlite,google]" openai
python cookbook/99_docs/agent_os/interfaces/whatsapp_images.py gemini
```

```bash
python cookbook/99_docs/agent_os/interfaces/whatsapp_images.py openai
```

Try “Illustrate a yellow sailboat on a blue lake.” Gemini returns an image directly. The OpenAI agent calls `generate_image`. Compare the two paths using the same prompt. WhatsApp accepts JPEG and PNG images.

### Remember a preference on either channel

[Chat memory](chat_memory.py) uses separate SQLite files for Telegram and WhatsApp. Complete setup for your chosen channel and set `OPENAI_API_KEY`. For Telegram, use its installation command above. For WhatsApp, install `uv pip install -e "libs/agno[os,sqlite]" openai ddgs`.

```bash
python cookbook/99_docs/agent_os/interfaces/chat_memory.py telegram
```

```bash
python cookbook/99_docs/agent_os/interfaces/chat_memory.py whatsapp
```

Send “Remember that I like origami.” Then send `/new` and ask “Which hobby did I mention?” The new session can use saved memories. Try the same question from another test user. The old sessions and preferences persist after shutdown.
