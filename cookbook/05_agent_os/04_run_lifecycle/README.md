# Follow a run from submission to completion

Run one server at a time on `127.0.0.1:7777`. Use an activated environment in both terminals at the repository root. Set `OPENAI_API_KEY` privately on the server. These examples can incur charges. Keep the unauthenticated server private, use fictional data and stop it with Ctrl+C when finished.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai httpx
```

## `background_run.py`

Ask why meteors glow. Each question creates a fresh session in `tmp/agent_os_background_run.db`.

```bash
python cookbook/05_agent_os/04_run_lifecycle/background_run.py
```

In the second terminal, run the client.

```bash
python cookbook/05_agent_os/04_run_lifecycle/background_run.py --demo
```

The client explicitly sends `background=true`, `stream=false`, and a
`session_id`. AgentOS returns HTTP 202 with `PENDING`. The client polls
`GET /agents/{agent_id}/runs/{run_id}?session_id=...` and prints the saved answer.
Run the client again and compare both IDs. Stop the server with Ctrl+C.

A database on the served agent is required because the detached task and poll
request use persisted run state. This mode does not support remote agents.

## `cancel_run.py`

Start the server with `OPENAI_API_KEY` in the first terminal. Each run creates a
new session in `tmp/agent_os_cancel_run.db`. A model call may incur charges
even if you cancel the run.

```bash
python cookbook/05_agent_os/04_run_lifecycle/cancel_run.py
```

In the second terminal, run the client.

```bash
python cookbook/05_agent_os/04_run_lifecycle/cancel_run.py --demo
```

The client starts the same HTTP 202/PENDING background flow, posts to
`/agents/{agent_id}/runs/{run_id}/cancel` with the returned `session_id`, and
polls the nested run route until the run stops. The response can include
`cancellation_stage`. A quick run may reach `COMPLETED` before cancellation
takes effect. Compare the two IDs on a second run, then stop the server
with Ctrl+C.

## `sse_reconnect.py`

Start the server with `OPENAI_API_KEY` set. The model requests can incur charges. The server saves sessions in `tmp/agent_os_sse_reconnect.db`.

```bash
python cookbook/05_agent_os/04_run_lifecycle/sse_reconnect.py
```

In a second terminal, choose one command. Each creates a fresh session.

```bash
python cookbook/05_agent_os/04_run_lifecycle/sse_reconnect.py --demo run
python cookbook/05_agent_os/04_run_lifecycle/sse_reconnect.py --demo continue
```

The first command asks a question. The second waits for a confirmation pause and approves only a simulated trip to Kyoto. It makes no booking.

The HTTP client disconnects after the first indexed event. It sends that index and the session ID to `POST /agents/{agent_id}/runs/{run_id}/resume`. Look for the next event number and the final answer. Keep the same server running during reconnection. Stop it with Ctrl+C when finished.

## `checkpoints.py`

Start this server on loopback. The comparison and continuation can incur model charges. This example and the next two use local SQLite files under `tmp/`. Keep these unauthenticated demos private and use only sample data. If starting with Uvicorn, use `--factory` with the module's `app`.

```bash
python cookbook/05_agent_os/04_run_lifecycle/checkpoints.py
```

In the second terminal, run the client.

```bash
python cookbook/05_agent_os/04_run_lifecycle/checkpoints.py --demo
```

The agent uses `checkpoint="tool-batch"`. The client calls the nested
`/checkpoints` route with `session_id`, selects the last interior boundary by its
`message_index`, and posts that value as `continue_from` to `/continue`.
`checkpoint_id` is a display ordinal; it is not the continuation coordinate.

Compare the original Paris and Kyoto answer with the new Paris-only run. Each demo starts a fresh session. If there is no interior checkpoint, check whether the agent used the tool. Stop the server with Ctrl+C.

## `hooks_in_background.py`

Run the AgentOS-wide mode:

```bash
python cookbook/05_agent_os/04_run_lifecycle/hooks_in_background.py --mode global
```

Send a request to `global-hooks-agent`. The global setting selects background execution for ordinary hooks. The HTTP route creates a fresh agent per request, and this SDK version drops the global setting on that copy. Both hooks therefore also use `@hook(run_in_background=True)`. Look for the request log and delayed result after the response. Guardrails still run in the foreground.

```bash
curl -X POST http://127.0.0.1:7777/agents/global-hooks-agent/runs \
  -F 'message=Explain background hooks in one sentence.' \
  -F 'stream=false'
```

Stop the first server. Start mixed mode and send one request at a time because the two judges share their configuration across runs. The agent and both judges can incur model charges.

```bash
python cookbook/05_agent_os/04_run_lifecycle/hooks_in_background.py --mode mixed
```

Then POST a run for `mixed-hooks-agent`. This mode leaves
`run_hooks_in_background` at its default so the plain hook and first
`AgentAsJudgeEval` block. The `@hook(run_in_background=True)` notification and
the second `AgentAsJudgeEval(run_in_background=True)` are scheduled after the
response.

```bash
curl -X POST http://127.0.0.1:7777/agents/mixed-hooks-agent/runs \
  -F 'message=Explain mixed hook execution in one sentence.' \
  -F 'stream=false'
```

Watch the server log for two evaluation summaries. Wait for background tasks to finish before stopping the server. The notification only prints a run ID.

## `unpack_archives.py`

Start the server with the OpenAI key. Files can be saved in the session and sent to the provider. Each run can incur charges.

```bash
python cookbook/05_agent_os/04_run_lifecycle/unpack_archives.py
```

In a new empty folder, create a UTF-8 file called `note.txt` containing `Launch code name: Raven`. Then run the following commands in that folder.

```bash
python -m zipfile -c notes.zip note.txt
curl -fsS http://127.0.0.1:7777/agents/unpack-agent/runs \
  -F 'files=@notes.zip;type=application/zip' \
  -F 'message=What is the launch code name? Quote the source file.' -F 'stream=false'
```

Look for Raven and `note.txt`. The pre-hook reads ZIP members in memory. It accepts uniquely named UTF-8 text files with extensions `.txt`, `.md`, `.csv` or `.json`. Keep each ZIP at or below 256 KiB with at most 16 entries and 64 KiB of expanded text across all archives. Check the run's `status` and `content` for input errors even on HTTP 200. The hook runs after upload, so these limits cannot enforce an HTTP request size limit. Use only small, trusted fixtures.

## Read the saved status

The initial response can say `PENDING` while AgentOS schedules a background run. Poll with both the run and session IDs until the status leaves `PENDING` or `RUNNING`. Check for `PAUSED`, `COMPLETED`, `CANCELLED`, `ERROR` or `REGENERATED`. A completion event can follow a cancellation event, so use the saved status to check the outcome. A cancelled agent or team can retain partial `content`. A workflow keeps completed `step_results`.

## Continue a paused run

Send the decision to the run's `/continue` endpoint. The form field depends on what paused.

| Component | Decision field | Error event | Example |
| --- | --- | --- | --- |
| Agent | `tools` | `RunError` | [Confirm a restart](../05_human_in_the_loop/basic.py) |
| Team | `requirements` | `TeamRunError` | [Supply answers in two rounds](../05_human_in_the_loop/user_input.py) |
| Workflow | `step_requirements` | `WorkflowError` | [Review a release](../05_human_in_the_loop/workflow_hitl.py) |

A resumed run can pause again. Resolve only the outstanding requests. The workflow example sends back the full array, including earlier decisions. A simple resume keeps the same run and session IDs. Regenerating an agent or team response creates a new run in the same session.
