# Test Log: 06_customize

## 28 December 2026 · Start with a FastAPI route

**PASS** Checked all eight examples locally, including customer and account routes, startup and shutdown, base route precedence, the eleventh request returning 429 with its own ID, authenticated discovery and browser preflight. Replayed event, dependency and response middleware requests with scripted replies. FastAPI emitted a duplicate operation ID warning for get_config.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### cors_and_security_key.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/06_customize/cors_and_security_key.py` from the repository root.

**Result:** The app factory rejected a missing key. The integration tests checked 401 for absent and wrong tokens, authenticated discovery, allowed and rejected CORS origins, and API documentation in development and production.

---

## 25 December 2026 · Local HTTP checks

Ran in the demo and development environments with fresh temporary state. Invoked each script with Uvicorn startup intercepted, then exercised the FastAPI app in process. Outbound connections were blocked. Provider replies and external clients used fixtures.

### route_conflicts.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/06_customize/route_conflicts.py` with the setup in the README. Check the custom endpoints and agent discovery.

**Result:** The base app kept `/` and `/health`. Both `/config` and `/agents` listed the agent. The default policy returned the standard health response and the error policy stopped startup.

---

### custom_middleware.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/06_customize/custom_middleware.py` with the setup in the README. Exercise a rolling minute and two overlapping requests.

**Result:** Ten successful requests and one 429 had distinct IDs and consecutive counts. The quota reset at 60 seconds. When the second request finished first, both retained their own request numbers and remaining quotas.

---

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Serve an existing FastAPI application and an agent through the same app.

**Result:** The local ASGI client saw Ada and Grace, the active account for 42 and the original agent ID. A simulated support run returned text without customer details or account tools. The lifespan marked startup and shutdown. Both interpreters used temporary SQLite and an intercepted Responses transport.

---

## Earlier checks

Tested on 2026-07-24 against Agno source commit
`37496c5ccd3be632cdbb97a9111a4a09999850fb`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the combined FastAPI/AgentOS application and queried
its base-app and discovery routes.

**Result:** The server booted, `/health` and `/config` returned HTTP 200, and
the preserved `/customers` route returned Ada and Grace. Config listed
`custom-base-app-agent`.

---

### route_conflicts.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the preserved-route policy example and queried both
conflicting base-app routes plus AgentOS discovery.

**Result:** With `preserve_base_app`, custom `/` and `/health` handlers remained
active (`owner=base_app`) while AgentOS `/config` returned HTTP 200 and listed
`route-conflict-agent`.

---

### lifespan.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Entered the custom lifespan, queried the live app, and exited
it to exercise startup, resync, and shutdown.

**Result:** Startup injected the AgentOS instance, appended `startup-agent`,
resynced the app, and `/health` and `/config` returned 200. Config returned
exactly `initial-agent` and `startup-agent`.

---

### custom_middleware.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Sent live health and discovery requests through the logging
and rate-limit middleware stack.

**Result:** `/config` returned HTTP 200 with `X-Request-Count`,
`X-RateLimit-Limit: 10`, and a decremented remaining-request header.
`/health` returned 200 and config listed `custom-middleware-agent`.

---

### response_middleware.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the live JSON and SSE clients through the response-body
ASGI wrapper, then queried health and discovery.

**Result:** The checked-in client completed one JSON run and one ten-event SSE
run. The public ASGI wrapper emitted exactly two notifications and captured
`Non-streaming capture works.` and `Streaming capture works.` respectively.
`/health` and `/config` returned 200; config listed
`response-middleware-agent`.

---

### custom_events.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the model-backed SSE client and inspected the served
agent through the live health and discovery routes.

**Result:** The `gpt-5.5` agent called `get_customer_profile`; the client
observed `CustomEvent` with `Ada Lovelace <ada@example.com>` in the live SSE
stream. `/health` and `/config` returned 200; config listed
`customer-profile-agent`.

---

### dependencies.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Posted a model-backed run with request-scoped dependencies,
then queried the server's health and discovery routes.

**Result:** The HTTP request supplied `{"robot_name": "Anna"}` and the completed
`gpt-5.5` response used the exact dependency value. `/health` and `/config`
returned 200; config listed `dependency-aware-agent`.

---

### cors_and_security_key.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Exercised anonymous and authenticated discovery plus a CORS
preflight, then queried authenticated health and config.

**Result:** Anonymous `/config` returned HTTP 401, the configured Bearer key
returned HTTP 200, and a preflight from `https://console.example.com` returned
that exact `Access-Control-Allow-Origin`. Authenticated `/health` and `/config`
returned 200; config listed `secured-agent`.

---

## Validation

- Recursive pattern validation: exactly 8 Python files checked, 0 violations.
- Every app imported, built OpenAPI, and exposed the expected routes.
- Every credentials-free server booted and returned HTTP 200 for its live
  health/discovery surface (or the expected authenticated equivalent).
- Targeted Ruff format and check passed.
- All eight examples passed live; no construction-smoke substitutions were
  used.

## 2026-12-20

### cors_and_security_key.py

**Status:** PASS

**Description:** Used FastAPI TestClient with `RUNTIME_ENV=dev` and `RUNTIME_ENV=prod`.

**Result:** `/docs`, `/redoc`, `/openapi.json` and `/docs/oauth2-redirect`
returned 200 in development. In production mode, they returned 401 without
a key and 404 with the key. In both modes, `/config` returned 401 without
a key and 200 with the key. The CORS preflight allowed the configured origin.

## Offline verification, 2026-12-24

Used the development and demo interpreters. The checks intercepted server startup and blocked outbound connections.

### cors_and_security_key.py

**Status:** PASS (offline)

Example command `.venvs/demo/bin/python cookbook/05_agent_os/06_customize/cors_and_security_key.py`

**Description:** Ran the real demo client against an in-process server in development and production mode with a synthetic key.

**Result:** Anonymous and authenticated discovery returned 401 and 200. The allowed preflight succeeded, another origin received 400 and production disabled the docs and schema. A missing key prevented startup.

---

### basic.py

**Status:** PASS (local, 2026-12-25)

**Description:** Check a FastAPI application alongside the AgentOS routes.

**Result:** In-process requests returned the sample customers and the support agent configuration. The lifespan changed state from ready to stopped. Verified with the development and demo interpreters with external connections blocked.

---

## AgentOS offline checks, 2026-12-25

Both development and demo Python ran the real in-process ASGI apps with temporary SQLite files. Network and process launches were blocked. Model responses were simulated. No live model or listening server was tested.

### custom_events.py

**Status:** PASS (offline)

**Description:** Stream a profile event from request state.

**Result:** The client displayed the sample name and email from a custom tool event.

---

### dependencies.py

**Status:** PASS (offline)

**Description:** Resolve a request dependency inside agent instructions.

**Result:** Anna reached the model prompt. The client displayed the fixture story.

---

### lifespan.py

**Status:** PASS (offline)

**Description:** Observe startup and shutdown through ASGI.

**Result:** Both agent IDs appeared in configuration. Shutdown cleared the ready flag.

---

### response_middleware.py

**Status:** PASS (offline)

**Description:** Forward both complete and split response frames.

**Result:** JSON and SSE reported the expected lengths. A split UTF-8 response with an early completion marker triggered one notification after the last frame. Oversized and headerless streams passed through without capture.

---
