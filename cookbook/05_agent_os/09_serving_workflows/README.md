# Serving workflows

Workflow authoring belongs in [`cookbook/04_workflows`](../../04_workflows/).
This lesson starts where authoring ends: it shows what AgentOS adds when a
Workflow becomes a served resource.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Serve a canonical two-step, database-backed Workflow. |
| `with_workflow_agent.py` | Chat with a WorkflowAgent over HTTP and reuse workflow history. |
| `with_input_schema.py` | Expose a Pydantic `input_schema` in workflow detail for structured clients. |
| `run_over_api.py` | Create a run, consume SSE events, and list persisted runs with raw `httpx`. |
| `ws_stream.py` | Stream workflow events through the genuine `/workflows/ws` WebSocket. |

## Prerequisites

Set `OPENAI_API_KEY` for the live Workflow, WebSocket, and WorkflowAgent
clients. Inspecting the served input schema does not call a model and needs no
external credentials.

## Write release notes

`basic.py` serves a two-step workflow at `http://127.0.0.1:7777`. Each request makes paid model calls to draft and edit a note. The server saves runs in `tmp/serving_workflows.db`. Install `agno`, `fastapi[standard]`, `sqlalchemy`, `openai`, `httpx` and `websockets` in your active environment.

```bash
python cookbook/05_agent_os/09_serving_workflows/basic.py
```

Open [the API reference](http://127.0.0.1:7777/docs) to inspect the workflow. In a second terminal run **one** of these commands. Each starts a fresh session.

```bash
python cookbook/05_agent_os/09_serving_workflows/run_over_api.py
python cookbook/05_agent_os/09_serving_workflows/run_over_api.py --stream
python cookbook/05_agent_os/09_serving_workflows/ws_stream.py
```

The HTTP client sends form fields to `POST /workflows/release-notes-workflow/runs`. Look for the edited note and a saved run ID from the session history. With `--stream`, each step appears as it starts. Let the stream finish before reading the history.

The WebSocket client connects to `/workflows/ws`, sends `start-workflow` and prints the event index at the start of each step. It prints the edited note and the completed run ID. A normal socket closure can produce a server log with code 1000 after the result.

To try another release, change the message in your chosen client. Stop the server with Ctrl+C before running another example.

## WorkflowAgent

Start the WorkflowAgent server:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/09_serving_workflows/with_workflow_agent.py
```

Then send a new topic and a history-aware follow-up:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/09_serving_workflows/with_workflow_agent.py --demo
```

The WorkflowAgent may invoke the workflow for new work or answer directly from
the persisted workflow history. `GET /workflows/{id}` reports
`workflow_agent: true`, so clients can identify the served behavior.

## Input schema

Start the input-schema server:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/09_serving_workflows/with_input_schema.py
```

Then inspect its served schema:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/09_serving_workflows/with_input_schema.py --demo
```

AgentOS serializes the Workflow's Pydantic model as `input_schema` in
`GET /workflows/{id}`. The control-plane chat client uses that schema to render
structured fields instead of one free-form message box.

The client displays `topic`, `focus_areas` and `target_audience` as required. The default for `sources_required` is 3. The server uses an `app()` factory on loopback and stores workflow data in `tmp/workflow_input_schema.db`.

To run the workflow, restart this server with `OPENAI_API_KEY`. The following optional request can incur charges. It asks for a research plan and suggests sources to consult.

```bash
curl -fsS http://127.0.0.1:7777/workflows/research-brief-workflow/runs \
  -F 'message={"topic":"Ocean","target_audience":"Students","focus_areas":["maps"]}' \
  -F 'stream=false'
```
