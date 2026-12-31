# Try the AgentOS API locally

Use the examples from the [API reference](https://docs.agno.com/reference-api/schema/workflows/execute-workflow) to compare an immediate response with a background run, save a draft, or schedule an echo. Start in the repository root with an active virtual environment and a fresh `tmp/` directory. These servers keep their SQLite files after shutdown.

Open two Bash terminals in the same working directory on a trusted machine. Leave other AgentOS and JWT authentication settings unset. In each terminal, paste the same temporary random token of at least 24 letters and digits from a password manager when prompted.

```bash
read -rsp 'Shared key: ' OS_SECURITY_KEY
printf '\n'
export OS_SECURITY_KEY
```

Use only sample data. The key grants shared access, and changing the key does not clear saved data. Start one server at a time on loopback. Wait for startup, then run the request in the second terminal. Stop the server with Ctrl+C and run `unset OS_SECURITY_KEY` in both terminals when done. The curl commands read the authorization header from standard input.

## Submit a workflow

Start [workflow_api.py](workflow_api.py) without a model provider.

```bash
uv pip install -U "agno[os,sqlite]"
python cookbook/99_docs/agent_os/reference_api/workflow_api.py
```

Ask the server to accept the run in the background.

```bash
curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/workflows/echo/runs \
  -F 'message=Hello' -F 'background=true' -F 'stream=false' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

Keep `run_id` and `session_id` from the **202** response. Change `background=true` to `background=false` to see the echoed `Hello` immediately. This server saves runs in `tmp/reference-echo.db`.

## Schedule the echo

Stop the previous server. This option uses `tmp/reference-scheduled-echo.db` and **runs enabled schedules** from that file each time you start it. Keep the local address out of any HTTP proxy configuration.

```bash
NO_PROXY=127.0.0.1 python cookbook/99_docs/agent_os/reference_api/workflow_api.py --scheduler
```

Create an enabled daily run at 09:00 UTC. Use a different name if the schedule already exists.

```bash
curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/schedules \
  -H 'Content-Type: application/json' \
  -d '{"name":"Daily echo","cron":"0 9 * * *","timezone":"UTC","endpoint":"/workflows/scheduled-echo/runs","payload":{"message":"Scheduled hello"}}' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

Copy the returned `id`. Disable this schedule before stopping the server and check for `"enabled": false`.

```bash
read -rp 'Schedule ID: ' schedule_id
curl --noproxy '*' --fail-with-body -H @- -X POST \
  "http://127.0.0.1:7777/schedules/$schedule_id/disable" \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

## Save a draft without running a model

Start [catalog_api.py](catalog_api.py) with the same dependencies. It stores drafts in `tmp/reference-catalog.db`.

```bash
python cookbook/99_docs/agent_os/reference_api/catalog_api.py
```

Create one draft. Save the returned `component_id`. To create another draft component, use a new name in both places.

```bash
curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/components \
  -H 'Content-Type: application/json' \
  -d '{"name":"Reference Agent","component_type":"agent","stage":"draft","config":{"name":"Reference Agent","model":{"id":"gpt-6.1-terra","provider":"OpenAI"}}}' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

## Run an agent or a team

Set `OPENAI_API_KEY` in the **server terminal only**. Model calls can incur charges. [run_api.py](run_api.py) stores runs and sessions in `tmp/reference-runs.db`.

```bash
uv pip install -U "agno[os,sqlite]" openai
python cookbook/99_docs/agent_os/reference_api/run_api.py
```

Send a greeting to the agent, then ask the team for an explanation. Each JSON response includes the content and IDs for that run. Reuse the agent's session ID for a follow-up.

```bash
curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/agents/reference-agent/runs \
  -F 'message=Hello' -F 'session_id=reference-session' -F 'stream=false' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"

curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/teams/reference-team/runs \
  -F 'message=Explain what an AI agent does in two sentences.' -F 'stream=false' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

## Send an A2A message

Restart the same server with A2A enabled. Agno needs the 1.x A2A SDK. This workflow echoes the message without a model key. The agent and team still need credentials for model calls.

```bash
uv pip install -U "agno[os,sqlite,a2a]" openai
python cookbook/99_docs/agent_os/reference_api/run_api.py --a2a
```

Try the A2A 0.3 compatibility request. The JSON-RPC method selects the operation on this workflow's endpoint. The response artifact should contain `Hello`.

```bash
curl --noproxy '*' --fail-with-body -H @- http://127.0.0.1:7777/a2a/workflows/reference-workflow \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":"request-1","method":"message/send","params":{"message":{"role":"user","messageId":"message-1","contextId":"workflow-session","parts":[{"kind":"text","text":"Hello"}]}}}' \
  <<< "Authorization: Bearer $OS_SECURITY_KEY"
```

## Compare the Python clients

Keep the same temporary `OS_SECURITY_KEY` in both terminals. Start [run_api.py](run_api.py) with `--a2a` as above. Both clients send `Ready for review` to the same workflow. Neither needs a model key.

Run the [AgentOS client](agentos_client.py) in the second terminal. It lists the available components, then uses the run and session IDs to fetch the saved reply.

```bash
python cookbook/99_docs/agent_os/reference_api/agentos_client.py
```

Now try the [A2A client](a2a_client.py). It discovers the workflow's Agent Card, sends the same message and reads the task back by ID.

```bash
python cookbook/99_docs/agent_os/reference_api/a2a_client.py
```

Look for `Saved reply Ready for review` in both. Change the message and rerun one client to see a new ID. Stop the server with Ctrl+C and unset the shared key in both shells.
