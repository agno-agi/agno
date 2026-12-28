# AgentOS guides

Start with [the market analyst](#one-agent-two-protocols) to call the same agent over A2A and AG-UI. You can also [draft a support reply with Codex](multi_framework/), connect a bot to a test chat or serve a docs assistant alongside a research team.

Run the commands from the Agno repository root in an activated virtual environment. Unless noted, server examples listen on `127.0.0.1:7777`. Leave `AGENT_OS_HOST` and `AGENT_OS_PORT` unset. Run one at a time. Press Ctrl+C to stop it before switching examples. Keep the API local and check [its health](http://127.0.0.1:7777/health) from another terminal.

Use sample data. Model, embedding, search and image requests can reach external providers and incur charges. Chat bots send real messages, may download attachments and store sessions in SQLite files under `tmp/`. Use dedicated test accounts and a fresh working directory for demo data.

The [API reference examples](reference_api/) show how to submit a workflow, save a draft, schedule an echo and call the same agent over HTTP or A2A.

## Check a support role locally

[Check a role](support_role.py) before adding it to a server. This script uses in-memory SQLite. It needs no token or model key.

```bash
uv pip install -e "libs/agno[os,sqlite]"
python cookbook/99_docs/agent_os/support_role.py
```

Look for `support allowed` and `internal blocked`. The script checks the run permission for a sample subject. See [managed roles](../../05_agent_os/26_authorization/) for examples that verify tokens on HTTP requests.

## Draft a customer update over MCP

[Serve the support agent](support_mcp.py) on a trusted machine. This local server has no authentication. Leave `AGNO_TELEMETRY` unset to use the individual telemetry settings. Set `OPENAI_API_KEY` before requesting a draft.

```bash
uv pip install -e "libs/agno[os,mcp,openai]"
python cookbook/99_docs/agent_os/support_mcp.py
```

Connect a Streamable HTTP client to `http://127.0.0.1:7777/mcp`. Call `get_agentos_config` and find `support`. Call `run_agent` with `agent_id` set to `support` and `message` set to “Exports are failing. We are investigating. Draft a customer update.” This sends the prompt to OpenAI and can incur charges. The agent has no delivery tool.

## Set a goal and review a proposal

[Your first goal](first_goal.py) starts Super Agent, CompanyOS and the scheduler. Use a private local environment with `OPENAI_API_KEY` set. Chat and scheduled checks can incur charges. The example uses `company.db` in the current directory. Use a fresh database for this walkthrough. Restarting with the same file resumes any active schedules.

```bash
uv pip install -e "libs/agno[os,openai,sqlite]"
python cookbook/99_docs/agent_os/first_goal.py
```

Open [the teams list](http://127.0.0.1:7777/teams) and look for Super Agent. Follow [Your first goal](https://docs.agno.com/guide/first-goal) to connect locally. Start with “Create a goal called Improve setup instructions. Leave it without a routine.” Check the goal under Company. Add a source and a routine only when ready to read external data. Review proposals before accepting them. Turn off any routine you created before stopping the server.

## Resume a stream on a second replica

[Two replicas](replica.py) share jobs and sessions in PostgreSQL. Redis carries live events and cancellation requests. Use dedicated local services and the same settings in both terminals. PostgreSQL needs permission to create tables. The defaults use the [local PostgreSQL container](../../scripts/run_pgvector.sh) on port 5532 and a standalone Redis on port 6379. Set `REPLICA_DB_URL` and `REPLICA_REDIS_URL` privately to use different endpoints. Keep the database and the Redis prefix separate from other deployments.

Set `OPENAI_API_KEY` in both terminals. A run makes a paid model request and can keep running after the client disconnects.

```bash
uv pip install -e "libs/agno[os,openai]" "psycopg[binary]" sqlalchemy redis
python cookbook/99_docs/agent_os/replica.py --port 7777
```

Use the same environment in the second terminal.

```bash
python cookbook/99_docs/agent_os/replica.py --port 7778
```

Start a request from a third terminal.

```bash
curl -fsSN http://127.0.0.1:7777/agents/resumable-stream-agent/runs \
  -F 'message=Write a detailed guide to PostgreSQL transaction isolation.' \
  -F 'stream=true' -F 'background=true'
```

Stop curl with Ctrl+C while the run is active. Set `RUN_ID`, `SESSION_ID` and `LAST_EVENT_INDEX` from the last event you read. Leave both servers running.

```bash
curl -fsSN http://127.0.0.1:7778/agents/resumable-stream-agent/runs/$RUN_ID/resume \
  -F "session_id=$SESSION_ID" -F "last_event_index=$LAST_EVENT_INDEX"
```

Look for the same run ID and higher event indexes. To try cancellation, stop curl and follow [the cancellation steps](https://docs.agno.com/agent-os/background-execution/multi-replica) before the run finishes. Both workers can claim jobs. Stop both servers after the run finishes. Saved sessions remain in PostgreSQL.

See the [CompanyOS guides](company_os/) for a source preview, triage routines and a manager that delegates release editing.

## Try the Studio examples in Python

[Research a release](studio_research.py) with a single agent, then run the same question as part of a team. Set `OPENAI_API_KEY`. Requests to OpenAI can incur charges. Web searches and Hacker News requests go to external services. Use public information only.

```bash
uv pip install -e libs/agno openai ddgs httpx
python cookbook/99_docs/agent_os/studio_research.py
python cookbook/99_docs/agent_os/studio_research.py --team
```

Check the tag, date and link against the release page. In team mode look for both delegated tasks. A release can be absent from the ten stories, or a lookup can fail. Check the results before relying on the answer.

[Review breaking changes](studio_review.py) runs locally with just Agno. The workflow requests a migration review only for the boolean `True`. Compare the outcomes for a missing field and the string `"true"`. Use a required boolean input schema when a malformed request must stop the workflow.

```bash
python cookbook/99_docs/agent_os/studio_review.py
```

## Filter a release search

[Release notes](release_notes.py) serves a small knowledge base. Set `AGENTOS_DEMO_DB_URL` to a dedicated PostgreSQL database with pgvector enabled. Set `OPENAI_API_KEY`. Seeding sends sample text for embedding and saves the three notes in `demo_release_contents` and `demo_release_vectors`. Model and embedding calls can incur charges. Restart without `--seed` to reuse the data.

```bash
uv pip install -e "libs/agno[os,openai]" "psycopg[binary]" pgvector
python cookbook/99_docs/agent_os/release_notes.py --seed
```

Use another terminal to ask for published notes from 2024 onward.

```bash
curl -fsS http://127.0.0.1:7777/agents/release-notes/runs \
  -F 'message=Search for API changes. Cite the sources.' -F 'stream=false' \
  --form-string 'knowledge_filters={"op":"AND","conditions":[{"op":"EQ","key":"status","value":"published"},{"op":"GT","key":"year","value":2023}]}'
```

Check the search result for pagination. Leave out the filter and compare the sources. The unfiltered result can also include API keys and draft batching. Client-supplied filters control search relevance. Enforce access to private content separately.

## Try a local app

Activate an environment at the repository root. Use a fresh terminal without
AgentOS security settings unless the example asks for a specific key. Start
one app at a time on a trusted machine. The local HTTP examples bind to
`127.0.0.1:7777`. Keep this port private. Use Ctrl+C to stop a server.

### Inspect a running server

Install the local SDK once. Start each example separately. With Uvicorn
use `--factory` for the `app()` functions below. The first three checks use
no model credentials. Send requests from another terminal.

```bash
uv pip install -e "libs/agno[os,openai]" httpx
python cookbook/99_docs/agent_os/shared_client.py
```

Open [the client status](http://127.0.0.1:7777/client-status) twice.
Look for `"open": true`. Stop the server and check the terminal for
`HTTP client closed: True`. No upstream request is sent.

```bash
python cookbook/99_docs/agent_os/timing.py
```

Run `curl -i http://127.0.0.1:7777/health`. Compare the `Server-Timing`
header with the one from `/config`. The measurement ends when the handler
returns a response. A streamed body can take longer.

```bash
export DEMO_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/99_docs/agent_os/browser_access.py
```

Try this preflight, then change the origin to `https://unrelated.example.com`.
Only the allowed site receives a matching allow-origin header. A plain
`GET /config` still needs a token. Close the demo shell when done.

```bash
curl -i -X OPTIONS http://127.0.0.1:7777/config \
  -H 'Origin: https://app.example.com' \
  -H 'Access-Control-Request-Method: GET' \
  -H 'Access-Control-Request-Headers: authorization'
```

### Follow a run from request to storage

Set `OPENAI_API_KEY` privately. These requests can incur charges. Choose
one server per run. The review and evaluation examples write SQLite data
in the current directory. Use a fresh directory for private test data.

```bash
python cookbook/99_docs/agent_os/hooks_server.py
```

Send a request and compare its `run_id` with the server's completion log.

```bash
curl -sS http://127.0.0.1:7777/agents/editor/runs -F stream=false \
  -F 'message=Shorten this sentence. We have added support for CSV exports.'
```

[Review a change](reviews.py), then ask a follow-up in the same session.
Both turns and their traces should appear in `reviews.db`.

```bash
python cookbook/99_docs/agent_os/reviews.py
```

In a second terminal, send both messages. Change the session ID to start over.

```bash
for prompt in 'Review a change from limit > 0 to limit >= 0.' 'Which test should I add?'; do
  curl -sS http://127.0.0.1:7777/agents/code-reviewer/runs \
    -F stream=false -F session_id=review --form-string "message=$prompt"
done
```

[Check a returns policy](returns_suite.py) with two deterministic scorers.
The suite records its runs in `support.db`.

```bash
python cookbook/99_docs/agent_os/returns_suite.py
```

In another terminal, submit the smoke case, then repeat with `{}` for
the full suite. Read the returned ID at `/eval-runs/{id}`. Check whether
each answer includes both `30 days` and `/returns`.

```bash
curl -sS 'http://127.0.0.1:7777/eval-suites/returns/runs?background=true' \
  -H 'Content-Type: application/json' -d '{"tag":"smoke"}'
```

### Compare two callers

[Issue access](issue_access.py) uses an in-memory list of open issues.
It stores sessions in `issue_access.db`. Keep this server local. In a
fresh Bash shell with the model key set, start the server in the background.

```bash
export DEMO_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/99_docs/agent_os/issue_access.py &
```

After startup, run this in the same shell. These are local test tokens.

```bash
for user in user-123 user-456; do
  token=$(python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["DEMO_SIGNING_KEY"],
    audience="issue-demo", scopes=["agents:read", "agents:run"], expires_in=900))' "$user")
  curl -sS http://127.0.0.1:7777/agents/issue-reviewer/runs \
    -H "Authorization: Bearer $token" -F stream=false \
    -F 'message=Read issue 42 in engineering/api.'
done
```

Check the tool results. Only `user-123` can read the June import issue.
A close request pauses for confirmation. Reject it to leave the issue open.
Use `fg` and Ctrl+C to stop the server, then close the shell.

### Connect an interface

Use dedicated test accounts. Keep the local API private. Forward only the
provider's webhook path. Model calls and provider operations can incur
charges. Chat bots send real messages. Use the [Slack](../../05_agent_os/17_slack/),
[Telegram](../../05_agent_os/18_telegram/) and [WhatsApp](../../05_agent_os/19_whatsapp/)
setup instructions for credentials and callback paths.

```bash
uv pip install -e "libs/agno[os,openai,agui,slack,telegram,mcp]"
```

| Command | What to try |
| --- | --- |
| `python cookbook/99_docs/agent_os/dashboard.py` | Ask what changed in the latest release via [AG-UI](../../05_agent_os/16_agui/). Look for a `ReleasePublished` event with version 2.4 and the release summary. |
| `python cookbook/99_docs/agent_os/support_interfaces.py` | With Slack configured, ask for help in a direct message and via AG-UI. Both routes use the agent listed at `/agents/support`. |
| `python cookbook/99_docs/agent_os/telegram_bot.py` | Send `/start`, then a meeting note and a follow-up about its owner. Use `meetings.db` for this test chat only. |
| `python cookbook/99_docs/agent_os/returns_bot.py` | Ask about returning an item. Supply a missing detail in a second message. Session history uses `returns.db`. |
| `python cookbook/99_docs/agent_os/docs_search.py` | Startup connects to the Agno Docs MCP server. Ask `/agents/researcher/runs` how to include history. Check the `search_docs` call and its source. |

[Record GitHub issue openings](issues.py) with `GITHUB_WEBHOOK_SECRET` set to a fresh random value
and `GITHUB_REPOSITORY` set to `owner/repo`. This example needs no model key
or GitHub API token. It writes `service.db` and `deliveries.db`.

```bash
python cookbook/99_docs/agent_os/issues.py
```

Configure a test repository's Issues webhook to send signed JSON to
`/github/events`. Redeliver an opening event, then compare with an edit.
Run `sqlite3 deliveries.db 'SELECT * FROM deliveries;'` to see one receipt
for the opening. Edits are ignored. See [the GitHub setup](../../05_agent_os/32_github/)
for delivery and repository settings.

### Compare construction times without a model call

[Measure the time to construct an editor](evaluation_app.py). Run it twice
from the same directory. Then serve the results from `tmp/evaluation.db`.

```bash
uv pip install -e "libs/agno[os]" openai
python cookbook/99_docs/agent_os/evaluation_app.py
python cookbook/99_docs/agent_os/evaluation_app.py
python cookbook/99_docs/agent_os/evaluation_app.py --serve
```

In another terminal, inspect [the results](http://127.0.0.1:7777/eval-runs).
Look for two different **Build editor** IDs. Each average excludes two warmup
iterations and covers 20 measured iterations.

### Send a support request

Use the same dependencies and set `OPENAI_API_KEY` privately in the server
terminal. Only sample data belongs here. Each agent run can incur charges.

[Choose the team members](support_team_factory.py) when the request arrives.

```bash
python cookbook/99_docs/agent_os/support_team_factory.py
```

Send this from another terminal. Repeat without the `factory_input` field.
Only the first request offers a technical specialist to the coordinator.
Inspect the member runs to see whether the coordinator used that specialist.
The team stores sessions in `tmp/support_team_factory.db`.

```bash
curl -fsS http://127.0.0.1:7777/teams/support-team/runs \
  -F 'message=What does prorated mean? Why did my invoice export time out?' \
  -F 'factory_input={"troubleshooting":true}' -F 'stream=false'
```

Stop that server. [Translate a ticket into a draft reply](ticket_interface.py)
with a custom interface. It returns a draft for a person to review.

```bash
python cookbook/99_docs/agent_os/ticket_interface.py
```

In another terminal, send both fields, then omit the subject to see the
validation error. For an application with its own routes, try the
[custom FastAPI example](../../05_agent_os/06_customize/basic.py).

```bash
curl -fsS http://127.0.0.1:7777/support/draft \
  -H 'Content-Type: application/json' \
  -d '{"subject":"CSV export","body":"My exported file is empty."}'
```

### Check authorization and public access

[Secure the runtime](secure_runtime.py) with your issuer’s verification key
in `JWT_VERIFICATION_KEY`. Keep the private signing key with the issuer.
No model key is needed to check discovery.

```bash
uv pip install -e "libs/agno[os]" "PyJWT[crypto]" openai
python cookbook/99_docs/agent_os/secure_runtime.py
```

In another terminal, compare anonymous `GET /config` (401) with requests from
your issuer. A valid non-admin token without `config:read` should return 403.
A token granting `config:read` should return 200.

[The public editor](public_editor.py) needs its own PostgreSQL development
database. Set `AGENTOS_DEMO_DB_URL` to a dedicated `postgresql+psycopg` URL
and `OPENAI_API_KEY` for the writing assistant. The server prepares shared
quota tables. Keep the product origin set to a test origin. Start in a new
terminal without JWT or service-key settings.

```bash
uv pip install -e "libs/agno[os]" "PyJWT[crypto]" openai "psycopg[binary]"
python cookbook/99_docs/agent_os/public_editor.py
```

Check that `GET /agents` lists only the assistant and `GET /config` returns
404. Stop the server. To compare operator access, set `JWT_VERIFICATION_KEY`
and restart with `--operators`. Anonymous config access should now return 401.
Public runs can still consume model credits. Review the
[public API guide](https://docs.agno.com/agent-os/public-surface) before use.

### Studio and CEL

[Register a search toolkit](studio_search.py) on a separate development
PostgreSQL database. Set `AGENTOS_DEMO_DB_URL` as above. Keep the API local.
Inspect `GET /registry` for `studio-db`, `websearch` and the Responses model.
Set `OPENAI_API_KEY` for model runs. Search queries go to external services.

```bash
uv pip install -e "libs/agno[os]" openai ddgs "psycopg[binary]"
python cookbook/99_docs/agent_os/studio_search.py
```

[Compare priorities](cel_priority.py) without a key. Only 6 exceeds the
threshold of 5. Then [route tickets by their prefix](cel_routing.py) with
`OPENAI_API_KEY`. The latter example makes two model requests.

```bash
uv pip install -e "libs/agno[cel]" openai
python cookbook/99_docs/agent_os/cel_priority.py
python cookbook/99_docs/agent_os/cel_routing.py
```

### Connect a test workspace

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
python cookbook/99_docs/agent_os/discord_announcements.py
python cookbook/99_docs/agent_os/slack_assist.py
python cookbook/99_docs/agent_os/slack_approval.py
```

## Discover agents over MCP

Use a dedicated local instance. Set the same private `OS_SECURITY_KEY` in both terminals and set `OPENAI_API_KEY` for the client. The server stores data in `tmp/mcp_basic.db`. The client sends the server configuration to its model and can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite,mcp]' openai
python cookbook/05_agent_os/14_mcp/basic.py
```

In the second terminal, check that the request without credentials returns 401. If it succeeds, stop and check the server's security key before continuing.

```bash
curl -i http://127.0.0.1:7777/config
python cookbook/99_docs/agent_os/inspect_agentos.py
```

Look for the Operations Agent and its ID, `operations-agent`. Only `get_agentos_config` is available to the client agent. Try asking for just the IDs. The key itself grants broader access, so keep it private. Stop the server with Ctrl+C.

## Support, release notes and approvals

Install the server dependencies and set `OPENAI_API_KEY` in the server terminal. All three servers save conversations in SQLite. Model requests can incur charges.

```bash
uv pip install -e "libs/agno[os]" openai
python cookbook/99_docs/agent_os/support_server.py
```

- [Support](support_server.py) serves `support`. Open [the API](http://127.0.0.1:7777/docs) and send two messages to `POST /agents/support/runs` with the same session ID. Try “Our plan has 53 seats” followed by “How many seats do we have?” Find the runs and traces in `tmp/support.db`.
- [Release editor](release_editor.py) serves `release-editor` and saves revisions in `tmp/releases.db`. Start it instead of the support server with `python cookbook/99_docs/agent_os/release_editor.py`. Run the [Python client](release_revision.py) in another terminal. Use the printed session ID in the second command to revise the first response.
- [Approvals](approvals_app.py) serves `data-manager`. Run `python cookbook/99_docs/agent_os/approvals_app.py` and request a simulated deletion for `demo-user`. Inspect the pending request in `GET /approvals`. Use the [approval guide](https://docs.agno.com/agent-os/approvals/overview) to reject it or approve and continue it. The tool only returns text. The decision persists in `tmp/approvals.db`.

```bash
python cookbook/99_docs/agent_os/release_revision.py
python cookbook/99_docs/agent_os/release_revision.py --session SESSION_ID
```

## One agent, two protocols

[finance_agent.py](finance_agent.py) serves `market-analyst` with four Yahoo Finance tools. Use a fresh shell without AgentOS auth settings and keep both protocols on loopback. Set `OPENAI_API_KEY` for model requests. Card discovery and the status check need no model key. State lasts for the life of the process.

```bash
uv pip install -e "libs/agno[os,a2a,agui]" openai yfinance
python cookbook/99_docs/agent_os/finance_agent.py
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

## Connect a test chat

Expose only the callback paths listed below through a public HTTPS proxy to the local server. Keep the rest of AgentOS private. With the server running, configure the callbacks for one test app, send the suggested prompt and check the reply. Afterward remove the test callbacks, close the proxy and stop the server. Use a private chat or a workspace containing only test data. Search and model tools can receive chat content.

### Slack

Follow [Slack setup](https://docs.agno.com/agent-os/interfaces/slack/setup). Use agent view and set `SLACK_TOKEN`, `SLACK_SIGNING_SECRET` and `OPENAI_API_KEY`. Slack Bolt checks incoming signatures. Forward `/slack/events` and `/slack/interactions`. Subscribe to `message.im` and `app_mention`. Start with `app_mentions:read`, `chat:write`, `assistant:write` and `im:history`. Reinstall the app after changing scopes.

```bash
uv pip install -e "libs/agno[os,sqlite,slack]" openai ddgs
```

For [report comparisons](slack_finance.py), ask for a side-by-side summary of two public earnings releases. Check the source links, reporting periods and units. Try comparing different reporting periods.

```bash
python cookbook/99_docs/agent_os/slack_finance.py
```

For [workspace research](slack_research.py), add `search:read.public`, `search:read.files`, `search:read.users`, `channels:history` and `users:read` for public test channels. Invite the bot to a sample channel. Ask “What did we decide about type hints and what does the Python documentation say?” Look for separate workspace and public sources. Try a topic with no Slack matches.

```bash
python cookbook/99_docs/agent_os/slack_research.py
```

The two design examples need `files:read` and `files:write` for attachments and results. Use a public sample poster. Image generation is optional.

- [Design team](slack_media_team.py) routes the request. Ask “What stands out in this poster?” Then ask for public examples of high-contrast signage.
- [Design workflow](slack_media_workflow.py) always runs analysis and research in parallel before writing a brief. Ask “Suggest one change to improve legibility.” Compare the result with a text-only request.

```bash
python cookbook/99_docs/agent_os/slack_media_team.py
```

```bash
python cookbook/99_docs/agent_os/slack_media_workflow.py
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
python cookbook/99_docs/agent_os/telegram_research.py
```

```bash
python cookbook/99_docs/agent_os/telegram_team.py
```

```bash
python cookbook/99_docs/agent_os/telegram_draft.py
```

```bash
python cookbook/99_docs/agent_os/telegram_streaming.py
```

### WhatsApp

Follow [WhatsApp setup](https://docs.agno.com/agent-os/interfaces/whatsapp/setup). Set `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_APP_SECRET`. Leave `WHATSAPP_SKIP_SIGNATURE_VALIDATION` unset. Forward GET and POST on `/whatsapp/webhook`. Enter the same verification token in Meta, subscribe to `messages` and add your test recipient. Check `GET /whatsapp/status` locally.

[WhatsApp images](whatsapp_images.py) offers two backends. For Gemini set `GOOGLE_API_KEY`. For the OpenAI image tool set `OPENAI_API_KEY`. Only the chosen backend needs credentials.

```bash
uv pip install -e "libs/agno[os,sqlite,google]" openai
python cookbook/99_docs/agent_os/whatsapp_images.py gemini
```

```bash
python cookbook/99_docs/agent_os/whatsapp_images.py openai
```

Try “Illustrate a yellow sailboat on a blue lake.” Gemini returns an image directly. The OpenAI agent calls `generate_image`. Compare the two paths using the same prompt. WhatsApp accepts JPEG and PNG images.

### Remember a preference on either channel

[Chat memory](chat_memory.py) uses separate SQLite files for Telegram and WhatsApp. Complete setup for your chosen channel and set `OPENAI_API_KEY`. For Telegram, use its installation command above. For WhatsApp, install `uv pip install -e "libs/agno[os,sqlite]" openai ddgs`.

```bash
python cookbook/99_docs/agent_os/chat_memory.py telegram
```

```bash
python cookbook/99_docs/agent_os/chat_memory.py whatsapp
```

Send “Remember that I like origami.” Then send `/new` and ask “Which hobby did I mention?” The new session can use saved memories. Try the same question from another test user. The old sessions and preferences persist after shutdown.

## Docs assistant and research team

[research_demo.py](research_demo.py) requires a dedicated PostgreSQL database with pgvector, write permission, `OPENAI_API_KEY` and access to `https://docs.agno.com/mcp` and web search. Set `AGENTOS_DEMO_DB_URL` to its `postgresql+psycopg://` connection URL. Set a private `OS_SECURITY_KEY` in both terminals. Leave other AgentOS authentication settings unset.

Startup can create tables. The optional `--seed` flag indexes one sample note and checks retrieval using paid embeddings. On later runs omit the flag to skip this preparation. The database retains notes, vectors and sessions.

```bash
uv pip install -e "libs/agno[os,postgres,pgvector,mcp]" openai ddgs
python cookbook/99_docs/agent_os/research_demo.py --seed
```

In the second terminal, check the registered components and ask about the sample note.

```bash
curl -fsS http://127.0.0.1:7777/config -H "Authorization: Bearer $OS_SECURITY_KEY"
curl -fsS http://127.0.0.1:7777/agents/workshop-assistant/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=Where is the workshop and when does it start?' -F stream=false
```

Look for the Cedar room at 10 am. Try an Agno question to use the documentation tools. For web research, change the run path to `/teams/research-team/runs` and ask for a three-point comparison with source links.

## Manage two stores, a registry or a schedule

Use one server at a time. Each requires a dedicated PostgreSQL database. Set `AGENTOS_DEMO_DB_URL` to its `postgresql+psycopg://` connection URL. Enable pgvector for the knowledge and registry examples. Startup can create tables. Set `OPENAI_API_KEY` for embeddings, model calls and scheduled runs. Changes persist between launches.

```bash
uv pip install -e 'libs/agno[os,postgres,pgvector,scheduler]' openai ddgs
```

### Separate knowledge stores

[Manage Knowledge](https://docs.agno.com/agent-os/knowledge/manage-knowledge) uses [agentos_knowledge.py](agentos_knowledge.py). The optional `--seed` writes two notes using paid embeddings. Omit it to start without adding the samples.

```bash
python cookbook/99_docs/agent_os/agentos_knowledge.py --seed
```

In another terminal, run `curl -fsS http://127.0.0.1:7777/config`. Look for `documents_knowledge` and `faq_knowledge` in `knowledge.knowledge_instances`. List each store with its ID. Compare the review policy with the release FAQ.

```bash
KNOWLEDGE_ID="paste-one-store-id"
curl -fsS "http://127.0.0.1:7777/knowledge/content?knowledge_id=$KNOWLEDGE_ID"
```

### Support catalog

[The Registry guide](https://docs.agno.com/agent-os/studio/registry) uses [registry_app.py](registry_app.py). Inspect the resources Studio authors can select. The support article store starts empty.

```bash
python cookbook/99_docs/agent_os/registry_app.py
```

In a second terminal, look for `calculator` and `websearch`. Change `tool` to `workflow` to find the triage workflow.

```bash
curl -fsS 'http://127.0.0.1:7777/registry?resource_type=tool'
```

### Weekly ticket review

[The Scheduler guide](https://docs.agno.com/agent-os/scheduler/overview) uses [scheduler_app.py](scheduler_app.py). Use an empty database. The poller can run previously saved schedules and incur charges. The script registers an agent and a sample ticket tool. It creates no schedule by itself.

```bash
python cookbook/99_docs/agent_os/scheduler_app.py
```

In a second terminal, try a single paid request before creating a weekly schedule. Expect ticket 42. Change the threshold to one day and look for both tickets. Disable any recurring schedule you create in the guide.

```bash
curl -fsS http://127.0.0.1:7777/agents/ticket-review/runs \
  -F 'message=List only tickets open for more than seven days.' -F stream=false
```

## A documentation assistant over MCP

[Serve a documentation assistant](mcp_server.py) for the [MCP guide](https://docs.agno.com/agent-os/mcp/mcp). Set `OPENAI_API_KEY`. The server connects to the public Agno Docs MCP server for search. Questions can incur model charges. SQLite persists sessions under `tmp/docs_agent.db`. Only send public sample questions.

```bash
uv pip install -e 'libs/agno[os,mcp,sqlite]' openai
python cookbook/99_docs/agent_os/mcp_server.py
```

Open the [server card](http://127.0.0.1:7777/mcp/server-card). The default tools include `run_agent`. Connect your MCP client to `http://127.0.0.1:7777/mcp` and ask `docs-agent` how to give an agent a tool. Check the source link in the answer.

Stop the server. Run it again to publish a single tool called `ask_docs`. It takes a `message` and needs no agent ID.

```bash
python cookbook/99_docs/agent_os/mcp_server.py --as-tool
```

## Serve managed roles or a user directory

[managed_access.py](managed_access.py) assigns roles in a dedicated test PostgreSQL database and records authorization decisions. Use a different empty database for each mode. Startup writes initial roles and, with `--directory`, sample profiles. Changes persist. Running the agent sends the prompt to OpenAI and can incur charges.

Set `COOKBOOK_DB_URL` to a disposable `postgresql+psycopg://` URL. Use a test issuer and set `JWT_VERIFICATION_KEY` to its RS256 public key, `AGNO_ADMIN_SUBJECT` to a separate administrator subject and `OPENAI_API_KEY` for model requests. Use a test account with subject `user-123`. Keep any signing keys with your issuer.

```bash
uv pip install -e 'libs/agno[os]' openai 'psycopg[binary]' 'PyJWT[crypto]'
python cookbook/99_docs/agent_os/managed_access.py
```

In a second terminal set `DEMO_TOKEN` to the sample user's token with audience `managed-roles-os`. The runner can read and run the research agent.

```bash
curl -fsS -H "Authorization: Bearer $DEMO_TOKEN" http://127.0.0.1:7777/agents
```

Stop with Ctrl+C. Point `COOKBOOK_DB_URL` at the other test database, add `--directory` and use a token with audience `managed-users-os`. The viewer can list agents but cannot run them. Compare the viewer's 403 on `/users` with the administrator's list of profiles.
