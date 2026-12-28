# Explore the AgentOS API

This lesson shows what serving an AgentOS actually creates. It mounts an agent,
team, workflow, and local knowledge base together, then uses raw HTTP to
discover the OS, run an agent with and without SSE streaming, and list the
persisted session.

## Files

| File | Description |
|---|---|
| `full_os.py` | Serves one agent, team, workflow, and Chroma-backed knowledge base on port 7777. |
| `run_over_http.py` | Calls `/config`, performs non-streaming and SSE agent runs, and lists the resulting session. |

## Endpoint map

| Primitive | Routes introduced |
|---|---|
| Agent | `GET /agents`, `POST /agents/getting-started-agent/runs` |
| Team | `GET /teams`, `POST /teams/getting-started-team/runs` |
| Workflow | `GET /workflows`, `POST /workflows/getting-started-workflow/runs` |
| Knowledge | `/knowledge/content`, `/knowledge/search`, `/knowledge/config` |
| Persistence | `GET /sessions` |
| Discovery | `GET /config` |

Agent run inputs are form fields, not a JSON body. Session lists are paginated
as `{ "data": [...], "meta": {...} }`.

## Prerequisites

Set `OPENAI_API_KEY` for paid model calls and document embeddings.
The server stores sessions and content metadata in `tmp/getting_started.db`
and vectors in `tmp/getting_started_chroma`. Start it from the repository
root to reuse both stores on restart. Use sample data on this local server.
Stop it with Ctrl+C after the walkthrough.

## Run

Start the server:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/01_getting_started/full_os.py
```

In another terminal, run the HTTP walkthrough:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/01_getting_started/run_over_http.py
```

Look for a run ID, a streamed answer and a completed run ID. Both calls use `getting-started-http-session`, so a fresh database should show one session.

Inspect the full discovery document directly.

```bash
curl http://127.0.0.1:7777/config
```
