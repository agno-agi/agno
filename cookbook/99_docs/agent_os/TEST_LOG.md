# AgentOS guide checks

## 28 December 2026 · Topic folders

**PASS** The six new folders keep all 53 public scripts and the Telegram helper together with their guides. Both interpreters repeated 55 in-process launcher health checks across the documentation tree, including 45 in these folders. See each folder for the providers simulated or skipped.

## 28 December 2026 · Server discovery and messaging

**PASS** Both interpreters exercised the local HTTP health route for 55 guide launchers across AgentOS, Agent UI and SDK. Database and vector initialization used temporary SQLite or substitutes where needed. The shared client opened and closed with the app. Optional A2A, Telegram and Slack packages came from local caches where missing. Checked A2A and AG-UI against a sample quote, four Slack and four Telegram examples, chat preference memory, WhatsApp media and the research demo with scripted providers. The Telegram settings tests covered all six entry points. Live webhooks, model calls, persistent PostgreSQL and provider delivery remain unverified.

### support_role.py · 2026-12-25

**Status:** PASS offline

**Description:** Ran `python cookbook/99_docs/agent_os/access/support_role.py` in both environments using in-memory SQLite.

**Result:** The managed role allowed a run on support and denied a run on internal. The script checks the permission directly. No identity provider or HTTP server was involved.

### support_mcp.py · 2026-12-25

**Status:** PASS offline

**Description:** Exercised `python cookbook/99_docs/agent_os/mcp/support_mcp.py` in both environments. Captured the Uvicorn settings and initialized a Streamable HTTP session against the app in process.

**Result:** Found eight tools, discovered support through `get_agentos_config` and received the scripted model response through `run_agent`. Both telemetry settings were off with the environment variable unset. Setting `AGNO_TELEMETRY=true` overrode only the agent setting during construction. No live provider or external MCP client was used.


### studio_research.py · 2026-12-25

**Status:** PASS offline

**Description:** Replayed `python cookbook/99_docs/agent_os/studio/studio_research.py` alone and with `--team` using scripted model, search and Hacker News responses in both environments.

**Result:** One agent received the release result. In team mode the leader received both members’ answers. The analyst read ten of twelve stories. A simulated timeout reached the leader as a reported lookup failure. Live sources and model choices remain unverified.

### studio_review.py · 2026-12-25

**Status:** PASS locally

**Description:** Ran `python cookbook/99_docs/agent_os/studio/studio_review.py` in both environments.

**Result:** Only a boolean true selected the migration branch. False, missing and string values selected the standard checklist. The evaluator also rejected the integer 1.

### release_notes.py · 2026-12-25

**Status:** PASS offline

**Description:** Replayed `python cookbook/99_docs/agent_os/applications/release_notes.py --seed` twice and once without the flag in both environments. Used temporary SQLite content records, a substitute vector store and scripted model responses.

**Result:** Three distinct notes survived repeated seeding. An incomplete count stopped startup. The HTTP request passed both conditions to the search tool. PgVector compiled the status match and integer year comparison. The simulated search returned only pagination with the filter and all three notes without it. Real PostgreSQL execution and live embeddings remain unverified.

### first_goal.py · 2026-12-25

**Status:** PASS offline

**Description:** Checked `python cookbook/99_docs/agent_os/runtime/first_goal.py` with the server launcher intercepted in both environments.

**Result:** Super Agent appeared under `/teams`. Created a local goal without routines and read it after rebuilding the app on the same temporary SQLite file. No Control Plane, scheduled checks or live model requests.

### replica.py · 2026-12-25

**Status:** PASS offline

**Description:** Exercised `python cookbook/99_docs/agent_os/runtime/replica.py --port 7777` and `--port 7778` in both environments. Checked both app factories with a local database substitute and two Redis client pairs sharing an in-memory server.

**Result:** Each app used the same database for its agent and durable queue. Events after index 0 replayed on the second transport at indexes 1 and 2. The first manager saw a cancellation from the second. The PostgreSQL adapter and custom URLs loaded with connections blocked. No real PostgreSQL, Redis, job execution or live provider.

### support_server.py · 2026-12-25

**Status:** PASS offline

**Description:** Replayed `python cookbook/99_docs/agent_os/applications/support_server.py` with the local app and scripted model responses in both environments.

**Result:** The follow-up after restarting the app used the first turn's context. Two runs persisted in the same temporary SQLite session. No live provider.

## 25 December 2026 · Local HTTP checks

Ran in the demo and development environments with fresh temporary state. Invoked each script with Uvicorn startup intercepted, then exercised the FastAPI app in process. Outbound connections were blocked. Provider replies and external clients used fixtures.

### shared_client.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/shared_client.py` with the setup in the README. Start the same app twice and read `/client-status` twice each time.

**Result:** Each lifespan kept the same open HTTP client across both requests and closed the handle on exit. No upstream HTTP call.

---

### timing.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/timing.py` with the setup in the README. Inspect response timing on successful and missing routes.

**Result:** The health, configuration and missing routes returned a numeric `Server-Timing` duration.

---

### browser_access.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/browser_access.py` with the setup in the README. Send preflights and unauthenticated requests from three browser origins.

**Result:** Both configured origins received matching CORS headers, including on 401 responses. An unrelated origin did not.

---

### hooks_server.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/hooks_server.py` with the setup in the README. Record when the last response body and the post-hook arrive.

**Result:** The final HTTP body preceded the hook. The log contained the same run ID as the JSON response.

---

### reviews.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/reviews.py` with the setup in the README. Restart the reviewer between two requests in the same SQLite session.

**Result:** The second request continued the earlier provider response. SQLite contained two runs and two traces.

---

### returns_suite.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/runtime/returns_suite.py` with the setup in the README. Start two background suites with a restart between them.

**Result:** The first passed both cases. Omitting the link in the second shipping response failed one case. Saved run lookup and comparison returned the expected baseline and shipping case.

---

### issues.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/issues.py` with the setup in the README. Submit signed fixture events and restart with the same SQLite files.

**Result:** Invalid signatures returned 403. Other repositories and edited issues were ignored. Replays were marked duplicate on a running app. Only one row remained after redelivery to a new app.

---

### dashboard.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/dashboard.py` with the setup in the README. Deliver a release tool event over the AG-UI stream.

**Result:** Saw `ReleasePublished` with version 2.4, a tool result containing the import fix and a text response before `RUN_FINISHED`. No browser or JavaScript client.

---

### telegram_bot.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/telegram_bot.py` with the setup in the README. Check `/start`, two private messages, a wrong secret and missing settings.

**Result:** The greeting used no model. The second request included the prior turn and SQLite held two runs for the chat. Invalid secrets returned 403. Missing credentials and development mode prevented startup.

---

### returns_bot.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/returns_bot.py` with the setup in the README. Verify a subscription and send two synthetic WhatsApp messages.

**Result:** Rejected a bad signature and accepted the challenge. Both replies targeted the expected sender and test phone. The second request continued the first response and SQLite held two runs.

---

### issue_access.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/access/issue_access.py` with the setup in the README. Compare two synthetic users, then reject a pending close request.

**Result:** The verified user could read the fixture. A second identity received `Access denied` even with a supplied user ID. Rejecting the paused close left the sample issue open.

---

### support_interfaces.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/support_interfaces.py` with the setup in the README. Serve Slack and AG-UI on one app.

**Result:** Rejected an invalid signature. A signed direct message led to a mock Slack reply. Agent discovery, AG-UI status and an independent streamed response passed.

---

### docs_search.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/99_docs/agent_os/interfaces/docs_search.py` with the setup in the README. Search twice using an in-memory FastMCP service.

**Result:** The model received only `search_docs`. Both requests returned a fixture source and the connection closed at shutdown. The live endpoint and its tool names remain unverified.

---

## AgentOS apps and Studio, 25 December 2026

All twelve scripts, including the FastAPI example, also imported in both
unmodified environments without access to optional package overlays.
Both development and demo used isolated temporary state, in-process ASGI
requests, synthetic identities and fixture model responses. The tests blocked
external connections. Both used cached optional dependencies for CEL and
Discord. Demo also used a cached Slack Bolt package. No live provider, hosted
workspace, Control Plane, web search or external database was exercised.

### support_team_factory.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Compare team membership for omitted, true and invalid troubleshooting input.

**Result:** Provider requests showed one or two available members. Both teams delegated work. The invalid input returned 400 without another provider request.

---

### ticket_interface.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Translate a ticket with a BaseInterface route and check its permission mapping.

**Result:** Valid, incomplete and failed requests returned 200, 422 and 502. With authorization enabled in the fixture, read-only and run grants returned 403 and 200.

---

### discord_announcements.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Handle a message and a follow-up in a simulated Discord thread.

**Result:** The real Discord event handler created one fake thread and delivered both fixture replies there. SQLite recorded its ID and the second model request referenced the prior response.

---

### slack_approval.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Check Slack webhook signatures and resume two simulated email requests.

**Result:** Unsigned events and interactions returned 403. A signed URL challenge succeeded. The agent paused twice. Approval returned a simulation and denial returned the review note. No email or Slack message was sent.

---

### slack_assist.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Assemble the Slack documentation assistant and verify webhook access.

**Result:** The signed URL challenge succeeded. Both unsigned webhook requests returned 403. The toolkit selected search_docs only. No MCP connection or Slack delivery was attempted.

---

### public_editor.py

**Status:** PASS (offline, assembly and discovery only, 25 December 2026)

**Description:** Assemble the public editor in both modes without PostgreSQL startup.

**Result:** Anonymous discovery returned the selected assistant. Config returned 404 in public-only mode and 401 in operator mode. Scoped test tokens yielded 403 and 200. The limits were 10 and 50. The fixture blocked SQL connections. Live quota enforcement, migrations and public runs remain unverified.

---

### secure_runtime.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Check runtime authorization with a temporary local RS256 issuer.

**Result:** Health stayed public. Config returned 401 without credentials, 403 with an unrelated permission and 200 with config:read. No model key was used.

---

### cel_routing.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Route two requests by the urgent prefix using the actual CEL evaluator.

**Result:** The respective provider requests used the urgent and normal agent instructions. The script printed the corresponding fixture results.

---

### studio_search.py

**Status:** PASS (offline, assembly and discovery only, 25 December 2026)

**Description:** Check Studio registry discovery without a live database.

**Result:** Registry data included studio-db, websearch and gpt-6.1-terra. Config selected studio-db. Database startup, hosted Studio, web search and publishing remain unverified.

---

### evaluation_app.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Measure editor construction twice and inspect the stored results.

**Result:** The two evaluations each measured 20 iterations. The eval-runs route returned both unique IDs and the performance type. No model key or provider request was needed.

---

### cel_priority.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run a model-free priority check through the CEL evaluator.

**Result:** Priority 5 selected the standard queue and 6 selected the priority queue. Both printed the same input. No provider request was made.

---

## Earlier checks

### inspect_agentos.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/99_docs/agent_os/mcp/inspect_agentos.py`. Start `cookbook/05_agent_os/14_mcp/basic.py` with a private test key before running the client.

**Result:** The local server returned 401 without credentials and 200 with the key. In both environments the real MCP client exposed just the configuration tool to the agent. The tool supplied the operations agent ID to the simulated model. Neither output nor model requests contained the test key.

---

Offline recheck on 24 December 2026 passed in both environments. The explicit required approval paused the deletion simulation and both resolutions passed.

## Local API guides, 24 December 2026

These checks ran in both development and demo with temporary SQLite files and intercepted OpenAI requests. Live model responses and the hosted control plane remain unverified.

### support_server.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/99_docs/agent_os/applications/support_server.py`. Serve the support agent with local tracing.

**Result:** Two requests in one session reused the first model response ID and saved both runs and two traces in SQLite. The check enabled the local OpenTelemetry SDK and flushed it before inspection.

---

### release_editor.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/99_docs/agent_os/applications/release_editor.py`. Submit two revisions and retrieve session history.

**Result:** Each local server handled five requests across two independent sessions. The HTTP forms and SDK used the same conversation when supplied the same ID.

---

### release_revision.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/99_docs/agent_os/applications/release_revision.py`. Use the Python client with and without `--session`.

**Result:** Three independent Python processes per environment started or continued a conversation on loopback. Both follow-ups sent the correct previous response ID. No API key was needed in the client processes.

---

### approvals_app.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/99_docs/agent_os/applications/approvals_app.py`. Resolve two simulated deletion requests, one each way.

**Result:** Both requests produced pending required approvals. Only approval returned the simulated deletion result on continuation. No user data changed.

---

## 2026-12-24

All checks below ran offline. Each filename is relative to `cookbook/99_docs/agent_os/`. The checks imported each module, then ran its entry point with the arguments shown, intercepted server startup and exercised the resulting application over in-process HTTP. The server target was `127.0.0.1:7777`. SQLite and other local state used a temporary directory.

The development environment supplied A2A 1.x, AG-UI and Slack Bolt. The demo environment supplied pyTelegramBotAPI. Its A2A SDK could not load the required 1.x client. Use the installation command in [README.md](README.md) before running that example. The WhatsApp and research demo checks ran in both environments.

### finance_agent.py

**Status:** PASS (offline)

**Description:** Checked the A2A card and AG-UI status, then used the same agent on both protocols. A simulated model requested the real price tool with a fake ticker.

**Result:** Both responses included the fixture price. AG-UI emitted tool and completion events. An empty quote produced the missing-price message.

### chat_memory.py telegram and chat_memory.py whatsapp

**Status:** PASS (offline)

**Description:** Ran each channel twice with simulated model calls to `update_user_memory` and `add_memory`. The memory manager used real SQLite storage.

**Result:** A saved hobby appeared in the original user's new sessions after rebuilding the app. A second user's prompt excluded it. Valid empty webhook updates were accepted and missing credentials returned 403.

### telegram_research.py

**Status:** PASS (offline)

**Description:** Built the bot twice and exercised the research agent with a local model substitute.

**Result:** Reasoning tools registered and both runs returned text. The status route responded and the webhook rejected a missing secret.

### telegram_team.py

**Status:** PASS (offline)

**Description:** Requested delegation to a different member on each run with a simulated coordinator.

**Result:** Researcher and writer replies reached the team output. The webhook accepted a test secret and rejected an unsigned request.

### telegram_draft.py

**Status:** PASS (offline)

**Description:** Ran the draft and editing steps twice with simulated models.

**Result:** The editor received the draft. The interface used the single-response mode. The status and webhook checks passed.

### telegram_streaming.py

**Status:** PASS (offline)

**Description:** Ran the workflow twice and inspected streamed events in both runs.

**Result:** Research and Write step events appeared in the stream. The writer received the research notes. The status and webhook checks passed.

### slack_finance.py

**Status:** PASS (offline)

**Description:** Ran the analyst twice with a simulated model. Tested a signed URL verification challenge and unsigned event and interaction requests.

**Result:** Reasoning tools registered, the agent returned text and only the signed challenge succeeded.

### slack_research.py

**Status:** PASS (offline)

**Description:** Checked the registered Slack tools and ran two local requests with a model substitute.

**Result:** Workspace search, thread and profile lookup were available. Message posting and file transfer tools were absent. The signed challenge passed and unsigned callbacks failed.

### slack_media_team.py

**Status:** PASS (offline)

**Description:** Used simulated requests to delegate separately to the visual analyst and the designer.

**Result:** Both members returned text. Only the designer exposed the image tool. Signed and unsigned callback checks passed.

### slack_media_workflow.py

**Status:** PASS (offline)

**Description:** Executed both parallel branches and the final step twice with local model responses.

**Result:** Both branch outputs reached the editor. The signed URL challenge succeeded and unsigned callbacks failed.

### whatsapp_images.py gemini and whatsapp_images.py openai

**Status:** PASS (offline construction and routing)

**Description:** Started each configuration twice with test credentials and inspected model options or registered tools.

**Result:** Gemini requested text and image output. The OpenAI toolkit exposed only image generation. The Meta challenge accepted the configured value and rejected an incorrect one. Signed empty updates succeeded and unsigned requests returned 403.

### research_demo.py and research_demo.py --seed

**Status:** PASS (offline with database operations simulated)

**Description:** Intercepted pgvector table access, insertion and search. Verified the demo's authentication and registration without running the external MCP connection.

**Result:** Missing settings stopped startup. Unseeded startup skipped insertion. Two seeded runs requested duplicate skipping and retrieval. An empty search stopped startup. Health was public. Configuration required the bearer credential and listed the assistant and team.

## Coverage limits

No network service, real bot, model, search provider, market feed or media tool ran. The checks used synthetic local request signatures and tested the application routes. Public callback registration and message delivery remain unverified. Database persistence used SQLite only. PostgreSQL, vector storage, MCP, provider access and charges remain unverified.

Ruff formatting, lint and import order, scoped mypy and the cookbook pattern check passed for the 12 scripts.

### agentos_knowledge.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/agent_os/applications/agentos_knowledge.py` in both environments with SQLite and Chroma substituting for PostgreSQL and pgvector. Embedding responses were simulated.

**Result:** A missing URL stopped setup. The empty start and two seeded starts returned both expected knowledge IDs. The review policy and release FAQ stayed in separate stores without duplicates.

---

### registry_app.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/agent_os/applications/registry_app.py` in both environments through the local API with SQLite and Chroma substituting for PostgreSQL and pgvector.

**Result:** The registry returned all eleven resource categories, including the triage workflow. Filtering returned the calculator and web search tools. The urgency check distinguished sample inputs. No model or search calls.

---

### scheduler_app.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/agent_os/applications/scheduler_app.py` in both environments using a temporary SQLite scheduler and in-process HTTP.

**Result:** The scheduler started and stopped. The client created, read and deleted a weekly schedule. Only ticket 42 exceeded seven days in the sample tool. No live model call, PostgreSQL server or scheduled execution was tested.

---

### mcp_server.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/agent_os/mcp/mcp_server.py` in each environment with a local search function and simulated OpenAI responses.

**Result:** The default card showed eight tools and the second exposed only ask_docs. Requests to run_agent and ask_docs each used the search fixture before returning a linked answer. The real upstream MCP connection was blocked offline, so card availability alone cannot confirm that search works.

---

## 25 December 2026 · Local service checks

### managed_access.py

**Status:** PASS (local HTTP with SQLite substitute)

**Description:** Exercised the default and `--directory` servers in development and demo Python with independent temporary SQLite databases, disposable RS256 tokens and a simulated OpenAI answer.

**Result:** Both rejected anonymous requests. The runner completed a research run. The viewer listed agents but received 403 on a run and the user directory. The administrator listed both profiles. Reusing the demo subject as administrator stopped startup. The PostgreSQL connection argument was checked. No live database, issuer or model was used.
