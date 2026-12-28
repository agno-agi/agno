# Factories

Use a factory when the caller changes which tools, model settings, or steps
a run needs. Register an `AgentFactory`, `TeamFactory`, or `WorkflowFactory`
with AgentOS and call its ID through the usual run endpoint.

## Preview a factory without a model key

From the repository root, install the local SDK in your active environment.
Build the same assistant for two callers.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai pyjwt
python cookbook/05_agent_os/21_factories/agent_factory.py --preview mira
python cookbook/05_agent_os/21_factories/agent_factory.py --preview sol
```

Compare the first line of each instruction string. The preview passes the
name in a `RequestContext`, just as AgentOS does for an incoming request.
It skips the server, database and model call.

## Run an example

Set `OPENAI_API_KEY` in the server terminal. Start one server at a time on port 7777. Leave it running
and send the matching request from another terminal. Successful requests
make paid OpenAI calls. Stop the server with Ctrl+C before switching examples.

The first seven examples store sessions in SQLite under `tmp/`. Use fictional names and sample messages. Keep these servers on loopback.
For `durable_queue.py`, set
`FACTORY_DEMO_DATABASE_URL` to an isolated PostgreSQL database before
starting the server. Install `uv pip install -e "libs/agno[postgres]"`. The default is `postgresql+psycopg://ai:ai@localhost:5532/ai`.
The durable queue creates tables and runs a worker in the server process.

### 01. Start a project

```bash
python cookbook/05_agent_os/21_factories/agent_factory.py
```

```bash
curl -sS http://127.0.0.1:7777/agents/tenant-assistant/runs \
  -F 'user_id=mira' \
  -F 'message=Help me launch a newsletter.' \
  -F 'stream=false'
```

Look for a greeting addressed to mira and a suggested first step. Change
`user_id` and try again. The name is supplied by the caller and is suitable
for personalization only.

### 02. Choose a research perspective

```bash
python cookbook/05_agent_os/21_factories/with_input_schema.py
```

```bash
curl -sS http://127.0.0.1:7777/agents/research-assistant/runs \
  -F 'message=Should we move the installation guide into the main README?' \
  -F 'factory_input={"persona":"skeptic","depth":2}' \
  -F 'stream=false'
```

Look for two numbered points in `content`. Change `depth` to 99 and repeat.
AgentOS returns HTTP 400 because the allowed range is 1 to 5. You can
inspect the schema at `GET /agents`.

### 03. Grant tools by role

```bash
python cookbook/05_agent_os/21_factories/with_jwt_rbac.py
```

Replace `TOKEN` with the viewer token printed by the server. Each local
token expires in 15 minutes and a restart invalidates previous tokens.

```bash
curl -sS http://127.0.0.1:7777/agents/workspace-assistant/runs \
  -H 'Authorization: Bearer TOKEN' \
  -F 'message=List my documents and invite pat@example.com.' \
  -F 'stream=false'
```

A viewer can list documents. Try the admin token to preview an invitation.
The tool sends no email. The guest token returns HTTP 403 before a model runs.

### 04. Compare subscription tiers

```bash
python cookbook/05_agent_os/21_factories/tiered_model.py
```

Replace `TOKEN` with the standard token printed by the server. Repeat
with the enterprise token. Each token expires after 15 minutes or on restart.

```bash
curl -sS http://127.0.0.1:7777/agents/tiered-assistant/runs \
  -H 'Authorization: Bearer TOKEN' \
  -F 'message=Which tier am I on? How can I plan my next project?' \
  -F 'stream=false'
```

Look for the tier in each reply. The factory sets low reasoning effort for
standard and high effort for enterprise. Both use the same model.

### 05. Ask two specialists

```bash
python cookbook/05_agent_os/21_factories/team_factory.py
```

```bash
curl -sS http://127.0.0.1:7777/teams/tenant-support-team/runs \
  -F 'user_id=acme' \
  -F 'message=I have a duplicate invoice and cannot log in. What should I try?' \
  -F 'stream=false'
```

Look for one response covering both billing and login issues for acme.
The support team coordinates the two specialists.

### 06. Draft and edit a release note

```bash
python cookbook/05_agent_os/21_factories/workflow_factory.py
```

```bash
curl -sS http://127.0.0.1:7777/workflows/tenant-content-pipeline/runs \
  -F 'user_id=acme' \
  -F 'message=Announce that users can now export their invoices as PDFs.' \
  -F 'stream=false'
```

Look for an edited announcement that mentions acme. The second step edits
the first step’s draft before the workflow returns it.

### 07. Recognize a returning user

```bash
python cookbook/05_agent_os/21_factories/async_factory.py
```

```bash
curl -sS http://127.0.0.1:7777/agents/sync-factory-agent/runs \
  -F 'user_id=mira' \
  -F 'message=What can this help desk do?' \
  -F 'stream=false'
```

```bash
curl -sS http://127.0.0.1:7777/agents/async-factory-agent/runs \
  -F 'user_id=mira' \
  -F 'message=I need help exporting an invoice.' \
  -F 'stream=false'
```

The second factory looks up mira’s previous sessions in SQLite. Look for
“Welcome back” in the reply. Try the second request with a new user ID
to get a first-time greeting.

### 08. Queue a writing request

```bash
python cookbook/05_agent_os/21_factories/durable_queue.py
```

```bash
curl -sS http://127.0.0.1:7777/agents/durable-writer/runs \
  -F 'background=true' \
  -F 'factory_input={"style":"limerick"}' \
  -F 'user_id=mira' \
  -F 'message=Write about a busy job queue.' \
  -F 'stream=false'
```

The server returns HTTP 202. Substitute the returned `run_id` and
`session_id` in this command and repeat until the status is `COMPLETED`.

```bash
curl -sS 'http://127.0.0.1:7777/agents/durable-writer/runs/RUN_ID?session_id=SESSION_ID'
```

Look for a limerick in the result. A worker can reconstruct validated
`factory_input` from the queued job. It cannot read the original HTTP
request, so avoid depending on `ctx.request` in a queued factory.

## How AgentOS resolves a factory

AgentOS validates the caller's `factory_input`, invokes the factory and
checks the type of the returned component. It applies the registered ID,
supplies the factory database when the component has none and enables
`store_events`. Keep shared resources like database connections outside
the factory. Return a fresh component per request.

Use `input_schema` for settings a caller can choose. For permissions, read
verified claims and scopes from `ctx.trusted` after authentication. In
`with_jwt_rbac.py`, the verified role determines which tools are available.
The tokens printed by `with_jwt_rbac.py` and `tiered_model.py` are for local demonstrations only.

A synchronous factory works well for in-memory configuration. Use an
asynchronous factory when configuration requires a lookup. In `async_factory.py`,
`asyncio.to_thread` keeps the SQLite query off the event loop.
