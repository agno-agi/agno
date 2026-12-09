# Vercel AI SDK cookbook test log

Tested on 2026-12-08 with Python 3.12, Node.js 25, the development `.venv`,
and the committed frontend lockfile. No provider API key was configured.

### basic.py

**Status:** PASS

**Description:** Imported the actual module and mounted its app through FastAPI
TestClient. Requested `/status` and a browser CORS preflight for `POST /chat`.

**Result:** Available status and HTTP 200 preflight permitting localhost:3000.
Model-backed conversation and history recall were not run without credentials.

---

### reasoning_agent.py

**Status:** PASS

**Description:** Imported the server with its native reasoning model and checked
status and CORS through TestClient.

**Result:** Status and preflight passed. Live reasoning remains unverified.

---

### agent_with_tools.py

**Status:** PASS

**Description:** Imported the weather-tool server and checked status and CORS
through TestClient.

**Result:** Status and preflight passed. Weather is fixed demo data. No live
model-selected tool call was run.

---

### human_in_the_loop.py

**Status:** PASS

**Description:** Imported the confirmation server and checked status and CORS.
The frontend DOM tests separately exercised both confirmation decisions through
real useChat requests and resumed SSE responses.

**Result:** Server smoke checks and frontend approval/rejection checks passed.
The Python email tool is simulated; no email is sent. Backend real-Agent/Team
continuation and admin-gate regressions passed in `test_vercel_hitl.py`.

---

### research_team.py

**Status:** FAIL

**Description:** Imported the finance/web team, checked status and CORS through
TestClient, then started the actual script with `.venv/bin/python`. Sent a real
HTTP `/chat` comparison request with curl.

**Result:** Server startup, status, CORS and SSE framing passed. The model run
returned `OPENAI_API_KEY not set`, followed by balanced finish parts and `[DONE]`.
A successful finance/web research demo still requires credentials and internet.

---

### frontend DOM integration tests

**Status:** PASS

**Description:** Ran `npm test`: four React DOM integration tests using the real
page, useChat, DefaultChatTransport and AI Elements, with deterministic SSE fetch
responses. Covers reasoning and text rendering, retained member tool results,
follow-up session IDs, no automatic repeat on normal tool completion, approval,
rejection, same-message continuation and HTTP 403 errors.

**Result:** 4 passed. These are DOM tests, not a browser layout or live model test.

---

### frontend build, types, lint and dependency audit

**Status:** PASS

**Description:** Ran `npm run typecheck`, `npm run lint`, `npm run build`, and
`npm audit` (also repeated by lockfile installation). Started the production
server and requested its homepage with curl.

**Result:** All checks passed; production homepage returned HTTP 200 with expected
content. Dependency audit reported zero vulnerabilities.

---

### frontend browser tests and dev server

**Status:** FAIL

**Description:** Installed Playwright Chromium and attempted the four browser
scenarios, including the mobile viewport. Also attempted `npm run dev` and
inspection through the available in-app browser.

**Result:** Chromium could not launch: macOS sandbox denied MachPortRendezvous
bootstrap registration. Browser access host was unavailable. Turbopack dev mode
could not start an FSEvent stream in this sandbox. No browser assertions ran and
no visual demo was verified. A second attempt with Webpack started but hit file-watcher limits (`EMFILE`).
A final workaround, `WATCHPACK_POLLING=true npm run dev -- --webpack --port 3002`,
started successfully and returned HTTP 200 with expected homepage content.
Production compilation and serving also passed.
The browser suite is available as `npm run test:browser` outside this sandbox.

---

### backend regressions and repository checks

**Status:** PASS

**Description:** Ran:

```bash
.venv/bin/pytest libs/agno/tests/unit/os/interfaces/test_vercel_stream.py libs/agno/tests/unit/os/interfaces/test_vercel_router.py libs/agno/tests/unit/os/interfaces/test_vercel_hitl.py -q
.venv/bin/pytest libs/agno/tests/unit/os/interfaces/test_agui*.py -q
source .venv/bin/activate
./scripts/format.sh
./scripts/validate.sh
ruff check cookbook/05_agent_os/33_vercel_ai_sdk
ruff format --check cookbook/05_agent_os/33_vercel_ai_sdk
git diff --check
```

**Result:** 126 Vercel tests and 55 AGUI tests passed. Format script succeeded;
unrelated baseline formatting it produced was restored to keep this PR scoped.
Validation was rerun afterward and passed, including mypy for agno and agnoctl.
The new cookbook's Ruff checks, cookbook pattern check (5 files, zero violations),
and final whitespace check passed.
