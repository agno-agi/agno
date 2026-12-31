# AgentOS

Serve an agent on your machine, make a request and inspect the stored session. Then add a team, a workflow or a knowledge base to the same API.

## Start here

From the repository root, use the [demo environment](../../scripts/demo_setup.sh) to start [Agno Assist](./00_quickstart/).

```bash
.venvs/demo/bin/python cookbook/05_agent_os/00_quickstart/agno_assist.py
```

Open [the configuration](http://127.0.0.1:7777/config) and find `agno-assist`. You can inspect the server without a model key. Follow the [quickstart](./00_quickstart/) to ask a question using OpenAI and the Agno docs.

For a complete exercise without a model or external service, try [searching six sample sessions](./31_session_filters/) or [changing a schedule in memory](./12_scheduler/#preview-a-schedule-locally).

For the built-in manager, see [Super Agent](../07_super_agent/). For goals, projects, tasks, sources and routines, see [Company OS](../08_company_os/).

## Learning path

| Lesson | What it teaches |
|---|---|
| [00_quickstart](./00_quickstart/) | Serve one documentation agent and send it a question. |
| [01_getting_started](./01_getting_started/) | Serve an agent, team, workflow and knowledge base together. Compare a regular HTTP response with a stream. |
| [02_databases](./02_databases/) | Set one default AgentOS database, choose a production backend, and manage schema migrations. |
| [03_python_client](./03_python_client/) | Use `AgentOSClient` for configuration, runs, sessions, memory, knowledge, evals, and authentication. |
| [04_run_lifecycle](./04_run_lifecycle/) | Treat runs as durable objects that can execute in the background, be cancelled, resumed, and checkpointed. |
| [05_human_in_the_loop](./05_human_in_the_loop/) | Pause runs for confirmation, user input, external execution, or persistent approval records, then resume them correctly. |
| [06_customize](./06_customize/) | Extend the FastAPI app with base apps, route policies, lifespans, middleware, events, dependencies, CORS, and a security key. |
| [07_security](./07_security/) | Secure AgentOS with JWTs, RBAC scopes, cookies, user isolation, service accounts, and a bring-your-own issuer. |
| [08_os_config](./08_os_config/) | Shape the control-plane manifest in Python or YAML and inspect the rendered `/config`. |
| [09_serving_workflows](./09_serving_workflows/) | Serve workflows over REST, SSE, and the workflow-only WebSocket surface. |
| [10_knowledge](./10_knowledge/) | Serve one knowledge base and manage its content through the AgentOS REST API. |
| [11_learnings](./11_learnings/) | Persist user profiles and memories, then read and manage them through the learnings API. |
| [12_scheduler](./12_scheduler/) | Run scheduled agents through AgentOS, REST, Python, and SchedulerTools with production-safe claiming. |
| [13_observability](./13_observability/) | Capture, read, filter, and route traces, then refresh and inspect AgentOS metrics. |
| [14_mcp](./14_mcp/) | Expose AgentOS as a scoped MCP server, drive its run lifecycle, and secure it with PAT or OAuth authorization. |
| [15_a2a](./15_a2a/) | Serve agents and teams over A2A, use the first-party client, inspect agent cards, and compose remote agents. |
| [16_agui](./16_agui/) | Serve standalone AG-UI agents and teams with tools, media, shared state, structured output, and backend HITL. |
| [17_slack](./17_slack/) | Connect agents, teams, and workflows to Slack with streaming UX, workspace tools, threaded sessions, peer bots, and HITL. |
| [18_telegram](./18_telegram/) | Serve Telegram bots with streaming replies, group mention filtering, media, commands, and multiple prefixes. |
| [19_whatsapp](./19_whatsapp/) | Serve WhatsApp assistants with interactive messages, media, reasoning, webhook verification, and multiple numbers. |
| [20_remote](./20_remote/) | Compose AgentOS, Agno A2A, and Google ADK services through RemoteAgent, RemoteTeam, and RemoteWorkflow. |
| [21_factories](./21_factories/) | Construct request-scoped agents, teams, and workflows from validated input and trusted identity. |
| [22_studio](./22_studio/) | Compose, version, inspect, and approve AgentOS components with the Registry, StudioTools, and components API. |
| [23_skills](./23_skills/) | Serve local skills through an Agent and execute checked-in skill scripts through the AgentOS run API. |
| [24_showcase](./24_showcase/) | Run the secure, traced capstone with RAG, web and finance research, a Team, and a real evaluation. |
| [25_agentos_tools](./25_agentos_tools/) | Answer platform ops questions (usage, latency, tool statistics) with an agent using AgentOSTools. |
| [26_authorization](./26_authorization/) | Replace the built-in scope check with managed roles, a user directory, an IdP, ReBAC, or your own provider. |
| [27_public_pages](./27_public_pages/) | Serve public documentation search and chat, then follow a protected page sync. |
| [28_compaction](./28_compaction/) | Keep long sessions inside the context window, and fold a session on demand over the `/compact` route. |
| [29_filesystem](./29_filesystem/) | Give two agents different permissions on the same files. |
| [30_background_tasks](./30_background_tasks/) | Persist jobs, follow background runs and recover interrupted work. |
| [31_session_filters](./31_session_filters/) | Search saved sessions by user, name or date and page through the matches. |
| [32_github](./32_github/) | Receive a GitHub App's signed deliveries for chosen repositories, hand each new issue or comment to a handler, and act with the App's installation token. |
| [33_msteams](./33_msteams/) | Serve Microsoft Teams agents, teams, and workflows in personal chats, group chats, and channels, with inbound media. |
| [34_components](./34_components/) | Save and restore agents, teams and workflows, discover registry entries and compare draft and published visibility. |
| [35_chart_responses](./35_chart_responses/) | Turn your data into a chart and compare it with a report assembled by a team. |

## Local ports

Stop a server with Ctrl+C before starting another on the same port.

| Port | Owner |
|---|---|
| 7777 | Most standalone servers |
| 7778 | `03_python_client/_server.py` and other in-folder `_server.py` files |
| 7779 | Standalone `15_a2a` servers or `31_session_filters/server.py` |
| 7780 | `20_remote/servers/agentos_server.py` |
| 7781 | `20_remote/servers/a2a_server.py` |
| 7782 | `15_a2a/multi_agent/weather_agent.py` |
| 7783 | `15_a2a/multi_agent/airbnb_agent.py` |
| 8001 | `20_remote/servers/adk_server.py` |

## Environment and runtime requirements

| Scope | Environment | Runtime |
|---|---|---|
| `00_quickstart` | `OPENAI_API_KEY` for agent runs | Internet access to `https://docs.agno.com/mcp` |
| `01_getting_started` | `OPENAI_API_KEY` | Local SQLite and Chroma |
| `02_databases/basic.py` | `OPENAI_API_KEY` for agent runs | Local SQLite |
| [Session media](./02_databases/) | `OPENAI_API_KEY` for agent runs | Local files by default. Use `--s3` only with a disposable prefix. |
| `02_databases/postgres.py` | `OPENAI_API_KEY`; optional `AGENTOS_USE_ASYNC_POSTGRES=true` | `./cookbook/scripts/run_pgvector.sh` |
| `02_databases/surreal.py` | `OPENAI_API_KEY`; optional `SURREALDB_*` overrides | `agno[surrealdb]` and `./cookbook/scripts/run_surrealdb.sh` |
| `03_python_client` | `OPENAI_API_KEY`; optional `OS_SECURITY_KEY` | In-folder server on port 7778 |
| `04_run_lifecycle` | `OPENAI_API_KEY` | Local SQLite |
| `05_human_in_the_loop` | `OPENAI_API_KEY` | Local SQLite for persistent approvals |
| `06_customize` | `OPENAI_API_KEY` for agent runs and `OS_SECURITY_KEY` for the CORS example | Local FastAPI app on port 7777 |
| `07_security` | Local signing keys. WorkOS needs a trusted JWKS file, issuer and audience. | [Local requests](./07_security/README.md#run-locally) use no model key. |
| `08_os_config` | `OPENAI_API_KEY` for agent runs | Python or YAML configuration on port 7777 |
| `09_serving_workflows` | No key for the input form. `OPENAI_API_KEY` for model calls. | Local workflow server on port 7777 |
| `10_knowledge` | `OPENAI_API_KEY` | Local SQLite and Chroma |
| `11_learnings` | No key for `--manual`. `OPENAI_API_KEY` for the agent. | Local SQLite |
| `12_scheduler` | No key for local previews. `--minute` can bill every minute until stopped. | SQLite for previews and PostgreSQL for recurring work |
| `13_observability` | No key for `filtering.py --request`. Set `OPENAI_API_KEY` for model calls. | Local SQLite and OpenTelemetry. The split trace store also needs a development ClickHouse instance. |
| `14_mcp` | `OPENAI_API_KEY`; `OS_SECURITY_KEY` for PAT security; provider values for AuthKit OAuth | Local SQLite and an MCP client |
| `15_a2a` | `OPENAI_API_KEY`; `OPENWEATHER_API_KEY` for the weather specialist | Standalone servers on ports 7779, 7782, and 7783; Node.js, `npx`, and internet access for OpenBNB |
| `16_agui` | `OPENAI_API_KEY`; `GOOGLE_API_KEY` for the media example | Local AG-UI servers; a CopilotKit frontend is optional for interactive UI testing |
| `17_slack` | Slack bot tokens and signing secrets; provider keys used by each served entity | Slack app configuration and a public HTTPS callback; construction smoke is valid without a live workspace |
| `18_telegram` | Bot tokens, `TELEGRAM_WEBHOOK_SECRET_TOKEN` and provider keys | `agno[telegram]` and a public HTTPS callback; construction smoke is valid without live bots |
| `19_whatsapp` | Meta access, phone-number, verify-token, and app-secret values; provider keys used by each served entity | A Meta app and public HTTPS callback; construction smoke is valid without live phone numbers |
| `20_remote` | Use `remote_agent.py --describe` without a model key. Set `OPENAI_API_KEY` for model calls, `GOOGLE_API_KEY` for ADK and `OS_SECURITY_KEY` for auth. | AgentOS on 7780, Agno A2A on 7781, Google ADK on 8001 and gateway on 7777 |
| `21_factories` | No key for `agent_factory.py --preview mira`. Set `OPENAI_API_KEY` for model calls. | SQLite or PostgreSQL via `FACTORY_DEMO_DATABASE_URL` for the durable queue |
| `22_studio` | `OPENAI_API_KEY`; `ANTHROPIC_API_KEY` for Claude-backed runs | Local synchronous SQLite for Registry and components CRUD |
| `23_skills` | `OPENAI_API_KEY` | Local sample-skill files with executable Python scripts |
| `24_showcase` | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `OS_SECURITY_KEY` | PostgreSQL with pgvector. `--prepare` indexes content and runs a paid evaluation. |
| `25_agentos_tools` | No key for `--report`. Set `OPENAI_API_KEY` to generate activity. | Local SQLite with tracing enabled |
| `26_authorization` | None for the terminal examples, a temporary JWT key for the API exercises | Disposable SQLite and local issuers. See the [server commands](./26_authorization/README.md). |
| `27_public_pages` | `OPENAI_API_KEY` and `PAGE_DEMO_SYNC_TOKEN` for the protected workflow | A dedicated pgvector database and a public HTTPS page index |
| `28_compaction` | `OPENAI_API_KEY` | SQLite by default, optional PostgreSQL via `COMPACTION_DB_URL`. AgentOS on 7777 for REST. |
| `29_filesystem` | No key for browsing local files | SQLite for the shared store, PostgreSQL for production examples |
| `30_background_tasks` | `OPENAI_API_KEY` and `DATABASE_URL` for the durable agent | An empty, dedicated PostgreSQL database for the queue |
| `31_session_filters` | None | In-memory SQLite and a local server on port 7779 |
| `32_github` | Use a temporary webhook secret and a fictional repository for [local delivery](./32_github/#try-a-local-delivery). | curl and OpenSSL locally. GitHub App credentials and a tunnel for live read-back. |
| `33_msteams` | Microsoft app IDs, passwords, and tenant IDs; provider keys used by each served entity | `agno[msteams]`, a Teams bot (Azure Bot or Teams Developer Portal), and a public HTTPS callback; live checks need a Teams tenant |
| `34_components` | `OPENAI_API_KEY` for model runs, `JWT_VERIFICATION_KEY` for user isolation | Local SQLite, PostgreSQL for the PgVector demo and optional sandbox configuration |
| `35_chart_responses` | `OPENAI_API_KEY` for model runs. The optional dashboard `--seed` runs twelve prompts. | Local SQLite and Agno OS to view interactive charts |

## One agent, several interfaces

To serve one agent over multiple protocols, pass it to each interface in the same process. Start with [A2A](./15_a2a/), [AG-UI](./16_agui/) or [Slack](./17_slack/) to set up that interface's dependencies and credentials.
