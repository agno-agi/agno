# Python client

Use `AgentOSClient` to discover and call a running AgentOS from Python. This
lesson covers configuration, agent runs, typed streaming events, sessions,
memory, knowledge, evaluations, and central Bearer authentication.

## Files

| File | Concept |
|---|---|
| `_server.py` | Shared AgentOS server with an agent, team, workflow, knowledge base, and eval suite |
| `01_connect.py` | Synchronous and asynchronous configuration discovery |
| `02_run_and_stream.py` | Non-streaming runs, typed SSE events, and cancellation |
| `03_sessions_and_memory.py` | Session lifecycle and memory CRUD |
| `04_knowledge.py` | Upload, status polling, list, search, and delete |
| `05_evals.py` | Accuracy and reliability evaluations, and eval suite runs, polling, and cancellation |
| `06_auth.py` | Default Bearer authentication headers |
| `07_background_agent.py` | Wait for AgentOS and run an agent in the background |
| `08_background_team.py` | Retrieve a team run from a second client |
| `09_background_workflow.py` | Inspect workflow results and failed steps |

## Prerequisites

- Use `.venvs/demo/bin/python` from the repository root.
- Set `OPENAI_API_KEY` for model, embedding, and evaluation calls.
- No external database is required. The server uses SQLite and local Chroma
  storage under `tmp/`.

## Start the server

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/_server.py
```

The server owns port `7778`. Its component IDs are stable:

- Agent: `assistant`
- Team: `research-team`
- Workflow: `qa-workflow`
- Eval suite: `assistant-quality`

In another terminal, run any client:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/01_connect.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/02_run_and_stream.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/03_sessions_and_memory.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/04_knowledge.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/05_evals.py
```

Use `get_config()` for synchronous discovery or `await aget_config()`
for asynchronous discovery. Agent, team and workflow submissions are
asynchronous and share the same call shape.

## Enable central Bearer auth

Set the same key for the server and authenticated client:

```bash
export OS_SECURITY_KEY="replace-with-a-secret"
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/_server.py
```

Then, from another terminal:

```bash
export OS_SECURITY_KEY="replace-with-a-secret"
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/06_auth.py
```

Set `headers={"Authorization": f"Bearer {security_key}"}` on the client.
Individual requests can override headers regardless of capitalization. Use
the final service URL because requests with explicit headers reject redirects.
For JWT, RBAC, and service accounts, see [Security](../07_security/).

## Background runs

Start the server without a security key for examples 07 through 09.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/07_background_agent.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/08_background_team.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/09_background_workflow.py
```

Use `background=True` to get a ticket immediately. Save its `run_id` and
`session_id` to retrieve the run later with the same credentials. You can
also pass `wait_for_completion=True` to submit once and poll until the run
stops or pauses. Set `wait_timeout` and `wait_poll_interval` in seconds.
The existing `wait`, `timeout` and `poll_interval` keywords still go to the
server as run arguments. The client constructor's `timeout` applies to each
HTTP request.

| Component | Read once | Resume waiting |
|---|---|---|
| Agent | `get_agent_run` | `wait_for_agent_run` |
| Team | `get_team_run` | `wait_for_team_run` |
| Workflow | `get_workflow_run` | `wait_for_workflow_run` |

These methods take the component ID, run ID and session ID. Wait methods
accept `timeout` and `poll_interval`. A timeout or cancelled wait leaves
the server run alone. Catch `agno.exceptions.RunWaitTimeout` to recover
`run_id` and `session_id`. With no deadline, polling gives up after three
consecutive retries on transport or transient HTTP errors. Append `_sync`
for blocking reads and waits.

`wait_until_ready()` checks `/health` by default. Use `path="/readyz"` if
your deployment exposes that endpoint. HTTP errors such as 401 and 403
propagate immediately.

Call `run.raise_for_status()` when you require a completed run. Catch
`agno.exceptions.RunStatusError` and inspect `status` to distinguish a
pause, cancellation, error or unfinished run. A regenerated run refers
to the original response that was superseded.

Workflows also report explicit failures in `run.failed_steps`. A successful
retry normally leaves only its final result. If the workflow intentionally
keeps failed results (for example, with `skip_on_failure`), inspect them
and use `raise_for_status(check_steps=False)` to check only the workflow
status. For required steps, verify their names, count and
`step.explicit_success is True`. Missing or malformed success values give
`None`, even when the legacy `step.success` defaults to true.

For background eval suites, see `05_evals.py`. It uses `get_eval_run` to poll
and `cancel_eval_run` to cancel.

See [Run lifecycle](../04_run_lifecycle/) for checkpoints and SSE resumption.
