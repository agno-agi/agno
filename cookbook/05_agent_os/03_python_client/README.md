# Python client

Start one local server, then choose a Python client that does what you need.
For discovery alone, you can leave the model key unset.

## Start the server

Use the demo environment at the repository root with Agno's `os`, `sqlite`
and `chromadb` extras and `openai` installed. Leave `OS_SECURITY_KEY` and
JWT settings unset except for the authentication example. The server binds
to `127.0.0.1:7778` and keeps SQLite and Chroma data under `tmp/`. Use
sample data. Set `OPENAI_API_KEY` on the server before starting it for
model calls, embeddings and evaluations. Those requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/_server.py
```

In a second terminal, inspect the configuration.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/01_connect.py
```

Look for `assistant`, `research-team` and `qa-workflow`. Add `--async` to
use `aget_config()`. The [server](_server.py) also registers an evaluation
suite called `assistant-quality`. Use `create_agent_os().get_app()` to build
the application from Python. Stop the server with Ctrl+C.

## Files

Run one command at a time. Each of these clients accepts `--stream`
to display the answer as events arrive.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/02_run_and_stream.py --stream
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/10_run_team.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/11_run_workflow.py
```

| Example | What to look for |
|---|---|
| [Agent](02_run_and_stream.py) | Calculator events before the share of a lunch bill |
| [Team](10_run_team.py) | Workshop topics in the team's final reply |
| [Workflow](11_run_workflow.py) | A single answer, even when the completion event contains all the text |
| [Sessions and memory](03_sessions_and_memory.py) | A workshop checklist, a run preview and a saved preference. Each invocation removes its own memory and session. |
| [Knowledge](04_knowledge.py) | A new note for each workshop. Search is filtered to its ID. After indexing, the client deletes the note even if search fails. If indexing stalls or fails, inspect the printed ID. |
| [Evaluations](05_evals.py) | A stored calculator evaluation. Choose one mode per run. |
| [Authentication](06_auth.py) | Read the assistant's tools with a bearer token. Add `--ask` for an authenticated model request. |
| [Background agent](07_background_agent.py) | Wait for server readiness and then the answer |
| [Background team](08_background_team.py) | Use a second client to retrieve a team result |
| [Background workflow](09_background_workflow.py) | Inspect failed steps before using the output |
| [Compare evaluations](12_compare_evals.py) | Compare the same calculator check across two suite runs |

## Choose an evaluation

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/05_evals.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/05_evals.py smoke
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/12_compare_evals.py
```

The default `reliability` mode checks whether the calculator received
10 and 5 for multiplication. Use `accuracy` to grade an answer with a
second model. Check the returned answer as well as the score. A model
error with nonempty text can still be graded. An empty score list stops
the script.

The `smoke` mode selects one registered case. Use `background` for both
cases, `cancel` to request cancellation or `posted` to send a case in the
request. Cancellation can race with completion. Read the saved suite status.

The comparison script runs the smoke case twice. Add `--baseline RUN_ID`
to reuse a previous smoke run and submit just the candidate. Evaluation
records remain in SQLite. A polling timeout leaves the server run alone.

## Structured messages

Pass a dictionary or a Pydantic model as `message` to any run or streaming
method. The client sends JSON in the existing text field. Strings, including
JSON you already encoded, go through unchanged. If serialization fails, the
client raises `ValueError` before submitting the run. Use finite numbers
and keys that stay distinct when encoded as JSON strings. Models are sent
with their field aliases and without computed fields, so the same model can
be the component's `input_schema`.

```python
from agno.client import AgentOSClient

client = AgentOSClient(base_url="http://localhost:7778")
request = {"topic": "AI infrastructure", "depth": 3}
await client.run_agent("assistant", message=request)
await client.run_team("research-team", message=request)
```

A component with an `input_schema` validates the JSON against that schema.
Without one, the component receives the JSON text.

## Enable central Bearer auth

Use the same private development key in both terminals. Stop the public server first. Replace the placeholder with a private test value and restart the server.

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
Individual requests can override headers regardless of capitalization.
The client only follows redirects within the same origin, or from HTTP to
HTTPS on the same host with default ports. Use the final
URL for readiness checks and background submissions, which reject redirects.
For JWT, RBAC, and service accounts, see [Security](../07_security/).

## Background runs

Start the server without a security key for examples 07 through 09.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/07_background_agent.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/08_background_team.py
.venvs/demo/bin/python cookbook/05_agent_os/03_python_client/09_background_workflow.py
```

Use `background=True` to get a ticket immediately. Save its `run_id` and
`session_id` to retrieve the run later with the same credentials.

To try this across two processes, start `_server.py` without `OS_SECURITY_KEY`
and keep it running. From the repository root, submit one run and copy the
two printed IDs into the second command. The first command can incur charges.
The second retrieves the existing run.

```bash
python cookbook/05_agent_os/03_python_client/08_background_team.py --submit-only
python cookbook/05_agent_os/03_python_client/08_background_team.py --resume RUN_ID SESSION_ID
```

The reader prints the current status and waits for the reply. If the wait
times out, repeat just the second command.

Pass `background=Wait(...)` to submit once and poll until the run stops
or pauses. The same option works for agents, teams and workflows.

```python
from agno.client import AgentOSClient, Wait

client = AgentOSClient(base_url="http://localhost:7778")
run = await client.run_workflow(
    workflow_id="qa-workflow",
    message="When should I use a workflow?",
    background=Wait(timeout=2400, poll_interval=2),
)
run.raise_for_status(expected_steps=["Answer"])
print(run.content)
```

For a workflow configured with `input_schema=PublishRequest` and a single
step named `publish`, pass the model directly.

```python
from pydantic import BaseModel


class PublishRequest(BaseModel):
    title: str
    draft: bool = False


run = await client.run_workflow(
    workflow_id="release",
    message=PublishRequest(title="Release notes"),
    background=Wait(timeout=2400),
)
run.raise_for_status(expected_steps=["publish"])
print(run.content)
```

`run.content` is the workflow's final output. A single function step that
returns text in `StepOutput.content` also makes that text available here.
Use `run.step_results` for the individual outputs of a multi-step workflow.

The client constructor's `timeout` applies to each HTTP request.
`Wait.timeout` limits the total time spent polling after submission.
`Wait()` has no overall deadline and polls every two seconds.
Extra keywords such as `timeout`, `wait` and `wait_timeout` on the run
methods still go to the server.

| Component | Read once | Resume waiting |
|---|---|---|
| Agent | `get_agent_run` | `wait_for_agent_run` |
| Team | `get_team_run` | `wait_for_team_run` |
| Workflow | `get_workflow_run` | `wait_for_workflow_run` |

These methods take the component ID, run ID and session ID. Wait methods
accept `timeout` and `poll_interval`. A timeout or cancelled wait leaves
the server run alone. Catch `agno.exceptions.RunWaitTimeout` to recover
`run_id` and `session_id`. With `background=Wait(...)`, any other polling
failure raises its parent class, `RunWaitError`, with the same IDs. Append `_sync` for blocking reads and waits.

Run polling retries transient errors and honors `Retry-After`. With a
timeout, it retries until the deadline. Without one, it stops after three
retries in a row, and a successful read resets the count.

`wait_until_ready()` checks `/health` by default. Use `path="/readyz"` if
your deployment exposes that endpoint. Startup checks retry temporary
failures until the readiness deadline. HTTP errors such as 401 and 403
propagate immediately.

Call `run.raise_for_status()` when you require a completed run. Catch
`agno.exceptions.RunStatusError` and inspect `status` to distinguish a
pause, cancellation, error or unfinished run. A regenerated run refers
to the original response that was superseded.

Workflows also report explicit failures in `run.failed_steps`. A successful
retry normally leaves only its final result. If the workflow intentionally
keeps failed results (for example, with `skip_on_failure`), inspect them
and use `raise_for_status(check_steps=False)` to check only the workflow
status.

Use `expected_steps=["fetch", "process", "publish"]` to require exactly
those top-level steps in that order. Each must report `success=True`.
Missing or malformed success values fail this check. A named group counts
as one step. Its children cannot stand in for top-level steps. A `Condition`
that evaluates to false reports success even though its steps did not run, so
inspect `run.step_results` if you need proof that they did. The check
sees the structure returned by the server. If a server has already
flattened a list of results, the client cannot recover the original grouping.
`expected_steps=[]` requires no returned results, including when the server
omits them.

By default, an explicit failure anywhere in the returned step tree also
raises `RunStatusError`. Setting `check_steps=False` skips that scan while
still enforcing workflow completion and any `expected_steps` you supplied.

A background eval suite run is polled with `get_eval_run` and cancelled with
`cancel_eval_run` in `05_evals.py`.

See [Run lifecycle](../04_run_lifecycle/) for checkpoints and SSE resumption.
