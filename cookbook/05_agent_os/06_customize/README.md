# Customize AgentOS

Choose the extension point that owns the behavior:

| Extension point | Use it for | Example |
|---|---|---|
| `base_app` | Mount AgentOS routes on an existing FastAPI application. | `basic.py` |
| `on_route_conflict` | Choose whether AgentOS or the base app owns duplicate routes. | `route_conflicts.py` |
| `lifespan` | Initialize resources or update components at process startup and clean up at shutdown. | `lifespan.py` |
| Middleware | Apply request, response, rate-limit, or integration behavior around the whole OS. | `custom_middleware.py`, `response_middleware.py` |
| Request data | Send custom events and per-request dependencies through served runs. | `custom_events.py`, `dependencies.py` |
| Settings and CORS | Set allowed browser origins and a shared OS security key. | `cors_and_security_key.py` |
| Authorization | Configure JWT, RBAC, user isolation, and service accounts. | [`07_security`](../07_security) |

## Setup

From the repository root:

```bash
./scripts/demo_setup.sh
export OPENAI_API_KEY=your-key
```

Every example listens on port 7777. Start one at a time.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Preserve a `/customers` route by passing an existing FastAPI instance as `base_app`. |
| `route_conflicts.py` | Keep custom `/` and `/health` handlers with `preserve_base_app` while retaining `/config`. |
| `lifespan.py` | Add a second agent at startup and call `agent_os.resync(app)`. |
| `custom_middleware.py` | Add logging and rate limiting, with the last-added middleware running first. |
| `response_middleware.py` | Observe JSON and SSE body frames with a public ASGI wrapper and no private response imports. |
| `custom_events.py` | Carry a typed custom tool event through the AgentOS SSE stream. |
| `dependencies.py` | Resolve an instruction template from request-scoped JSON dependencies. |
| `cors_and_security_key.py` | Set browser origins, require a Bearer token with `AgentOSSettings`, and serve docs only in development. |

## API documentation

By default, AgentOS serves Swagger UI at `/docs`, ReDoc at `/redoc`, and the
OpenAPI schema at `/openapi.json`. Pass `docs_enabled` directly to `AgentOS`
to serve them only in development.

```python
import os

from agno.os import AgentOS, AgentOSSettings

agent_os = AgentOS(
    agents=agents,
    db=db,
    docs_enabled=os.getenv("RUNTIME_ENV", "dev") == "dev",
    settings=AgentOSSettings(os_security_key=os.environ["OS_SECURITY_KEY"]),
)
```

If you omit `docs_enabled`, AgentOS uses `settings.docs_enabled`, which
defaults to the `DOCS_ENABLED` environment variable or `True` when unset.
Passing `True` or `False` directly overrides that value for this instance
and leaves the supplied settings unchanged. Existing imports of
`AgnoAPISettings` from `agno.os.settings` still work.

If you supply a FastAPI `base_app`, it keeps its own docs routes unless you
pass `docs_enabled=False` directly to `AgentOS`. Passing it also puts
`/docs`, `/redoc`, `/openapi.json` and `/docs/oauth2-redirect` behind the
same authentication as other routes, so your own handlers at those paths
need a token. Explicit authentication exclusions still apply. Without
`docs_enabled=False`, those four paths stay public.

## Preserve health checks and limit requests

Start one server at a time in a fresh terminal. These requests use no model
credentials. The servers listen on `127.0.0.1:7777` and store local SQLite
data under `tmp/`. Stop each with Ctrl+C. When launching with Uvicorn, use
`--factory` because both files expose an `app()` function.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/route_conflicts.py
```

In another terminal, check the original health contract and the new agent.

```bash
curl -fsS http://127.0.0.1:7777/health
curl -fsS http://127.0.0.1:7777/agents
```

Look for `custom_ok` and `route-conflict-agent`. Try changing the policy to
`"error"` to catch the overlap at startup. Stop the server, then run the
middleware example.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/custom_middleware.py
```

From another terminal, send eleven requests in less than a minute.

```bash
for n in {1..11}; do curl -si http://127.0.0.1:7777/health; done
```

The last response should be HTTP 429. Match its `X-Request-ID` to the log.
Try changing the limit and restarting. This single-worker demo keeps a
rolling minute of timestamps per client address. Each worker has its own
quota and inactive clients leave entries behind.

## Run the servers

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/basic.py
```

The base app serves the customer list and a sample account. The agent has no account lookup tool. Discovery works without a model key. Use only sample data on this local server. Sending a support request requires `OPENAI_API_KEY` and can incur model charges. Agent sessions use `tmp/agent_os_custom_base_app.db`.

```bash
curl http://localhost:7777/customers
curl http://localhost:7777/account/42
curl http://localhost:7777/config
```

Middleware runs in reverse registration order. The last middleware you add sees the request first.

## Protect discovery and allow a browser origin

Set the same private `OS_SECURITY_KEY` in both terminals. Use a temporary key for this local server. These requests need no model key.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/cors_and_security_key.py
```

In the second terminal, try discovery without a token, then send the key.

```bash
curl -i http://127.0.0.1:7777/config
curl -i -H "Authorization: Bearer $OS_SECURITY_KEY" http://127.0.0.1:7777/config
```

The first request returns 401. The second returns 200 with `secured-agent` in the response. To see whether the browser may send that header, make a preflight request.

```bash
curl -i -X OPTIONS http://127.0.0.1:7777/config \
  -H 'Origin: https://console.example.com' \
  -H 'Access-Control-Request-Method: GET' \
  -H 'Access-Control-Request-Headers: Authorization'
```

Look for `access-control-allow-origin: https://console.example.com`. Try a different origin and expect 400. Passing `cors_allowed_origins` replaces the default origins. Stop with Ctrl+C. Restart with `RUNTIME_ENV=prod` to disable `/docs` and `/openapi.json`.

## Inspect startup and run data

These four examples use an `app()` factory, listen on loopback and keep SQLite files under `tmp/`. Start one server at a time. Stop with Ctrl+C. Use only synthetic request data.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/lifespan.py
```

No API key is needed for discovery. In another terminal run `curl -fsS http://127.0.0.1:7777/config`. Look for `initial-agent` and `startup-agent` and check the server log at shutdown.

For the next three servers, set `OPENAI_API_KEY` on the server. Model calls can incur charges.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/custom_events.py
```

```bash
.venvs/demo/bin/python cookbook/05_agent_os/06_customize/custom_events.py --demo
```

Repeat both commands with the file you want to try.

| File | What to look for |
|---|---|
| `custom_events.py` | A streamed profile event for Sam Lee. Change the sample name in the client and run it again. |
| `dependencies.py` | The request supplies Anna as the robot name in a one-sentence story. |
| `response_middleware.py` | The client sends both JSON and streaming requests with `X-APP-UUID`. The server logs character counts for small responses after the last body frame. Above 64 KiB, it stops capturing and keeps forwarding. |
