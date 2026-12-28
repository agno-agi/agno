# Serve a workflow

## Inspect the input form without a model key

Start [with_input_schema.py](with_input_schema.py) from the repository root in an activated environment. Use a second terminal with the same environment for the client commands. Leave `AGENT_OS_BASE_URL` and `AGENT_OS_WS_URL` unset to use the local server.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai httpx websockets
python cookbook/05_agent_os/09_serving_workflows/with_input_schema.py
```

Then inspect its served schema:

```bash
python cookbook/05_agent_os/09_serving_workflows/with_input_schema.py --demo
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

Stop each server with Ctrl+C before starting another. These examples share port 7777. Keep the unauthenticated servers private and use fictional inputs. For the next two examples, set `OPENAI_API_KEY` on the server. Model requests can incur charges.

## Write release notes

`basic.py` serves a two-step workflow at `http://127.0.0.1:7777`. Each request makes paid model calls to draft and edit a note. The server saves runs in `tmp/serving_workflows.db`.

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

## Ask a follow-up about a release brief

Start [with_workflow_agent.py](with_workflow_agent.py). A WorkflowAgent can call the workflow for a new request or answer a question from earlier results. The two steps draft a brief and add a task for the release owner.

```bash
python cookbook/05_agent_os/09_serving_workflows/with_workflow_agent.py
```

In the second terminal, send both questions.

```bash
python cookbook/05_agent_os/09_serving_workflows/with_workflow_agent.py --demo
```

The client checks `workflow_agent` in the workflow detail, then asks for a checkout release brief and the recommended next step. Look for two run IDs in one session. The follow-up should mention replaying a sample order on staging. Check the server log to see when the agent calls `run_workflow`.

Run the client again to start a fresh session. Earlier conversations stay in `tmp/workflow_agent.db`. Try changing the follow-up to request a new brief. See [Workflows](../../04_workflows/) for more ways to build the steps.
