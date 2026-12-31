# AG-UI

AG-UI is an event-stream protocol between an agent backend and an interactive
frontend. AgentOS translates Agent and Team run events into AG-UI text, tool,
reasoning, state, and lifecycle events, while keeping the model, tools,
sessions, and approval state on the server.

Every example in this folder is a standalone server. A client sends a
`RunAgentInput` to `POST {prefix}/agui` and receives
`text/event-stream`. The same interface exposes `GET {prefix}/status`; with the
default empty prefix those routes are `POST /agui` and `GET /status`.

## Files

| File | What it teaches |
|---|---|
| `basic.py` | Mount one agent at the default `/agui` and `/status` routes. |
| `agent_with_tools.py` | Contrast a Python backend tool with a frontend-supplied external-execution tool. |
| `structured_output.py` | Stream a response constrained by a Pydantic output schema. |
| `reasoning_agent.py` | Translate Agno reasoning lifecycle events into AG-UI reasoning events. |
| `agent_with_media.py` | Pass AG-UI image, audio, video, and document parts to Gemini. |
| `shared_state.py` | Send state snapshots and JSON Patch deltas as session state changes. |
| `human_in_the_loop.py` | Approve or decline a simulated email using `requires_confirmation`. |
| `research_team.py` | Stream a coordinated Team and its member activity over AG-UI. |
| `multiple_instances.py` | Mount two independent AG-UI interfaces on one AgentOS. |
| `openui/` | Render an Agent as streaming charts, follow-ups, and validated forms with OpenUI. |

## Prerequisites

From the repository root, activate your virtual environment. Set only the key for the example you run, in the server terminal. Requests can incur model charges.

For the OpenAI examples, set `OPENAI_API_KEY` and install the dependencies.

```bash
uv pip install -e "libs/agno[agui,os,sqlite]" openai ddgs
```

For `agent_with_media.py`, set `GOOGLE_API_KEY` and install the Google extra.

```bash
uv pip install -e "libs/agno[agui,os,sqlite,google]"
```

`research_team.py` also needs internet access for `WebSearchTools`.
Model calls can incur charges. The reasoning example uses both a dedicated
reasoning model and an answer model and stores sessions in `tmp/agui_reasoning.db`.

## Run

Start one example at a time; every standalone server uses port 7777:

```bash
python cookbook/05_agent_os/16_agui/basic.py
python cookbook/05_agent_os/16_agui/agent_with_tools.py
python cookbook/05_agent_os/16_agui/structured_output.py
python cookbook/05_agent_os/16_agui/reasoning_agent.py
python cookbook/05_agent_os/16_agui/agent_with_media.py
python cookbook/05_agent_os/16_agui/shared_state.py
python cookbook/05_agent_os/16_agui/human_in_the_loop.py
python cookbook/05_agent_os/16_agui/research_team.py
python cookbook/05_agent_os/16_agui/multiple_instances.py
```

The [`openui/`](openui/) example includes its own React client. Follow its
README to generate the OpenUI component prompt, run `openui/server.py`, and
start the frontend.

Point an AG-UI client such as CopilotKit or the AG-UI Dojo at the matching
endpoint:

| Running file | POST event stream | Status |
|---|---|---|
| `basic.py` | `http://127.0.0.1:7777/agui` | `http://127.0.0.1:7777/status` |
| `agent_with_tools.py` | `http://127.0.0.1:7777/tools/agui` | `http://127.0.0.1:7777/tools/status` |
| `structured_output.py` | `http://127.0.0.1:7777/structured-output/agui` | `http://127.0.0.1:7777/structured-output/status` |
| `reasoning_agent.py` | `http://127.0.0.1:7777/reasoning/agui` | `http://127.0.0.1:7777/reasoning/status` |
| `agent_with_media.py` | `http://127.0.0.1:7777/media/agui` | `http://127.0.0.1:7777/media/status` |
| `shared_state.py` | `http://127.0.0.1:7777/shared-state/agui` | `http://127.0.0.1:7777/shared-state/status` |
| `human_in_the_loop.py` | `http://127.0.0.1:7777/human-in-the-loop/agui` | `http://127.0.0.1:7777/human-in-the-loop/status` |
| `research_team.py` | `http://127.0.0.1:7777/research-team/agui` | `http://127.0.0.1:7777/research-team/status` |
| `multiple_instances.py` | `http://127.0.0.1:7777/chat/agui` and `http://127.0.0.1:7777/analyst/agui` | `/chat/status` and `/analyst/status` |
| `openui/server.py` | `http://127.0.0.1:7777/agui` | `http://127.0.0.1:7777/status` |

Each example exposes an `app()` factory. Running the file starts it at `127.0.0.1:7777`. If you use
Uvicorn directly, select the module's `app` with `--factory`. The demos are
unauthenticated. Keep the server private and send sample data only. Agent
runs can call external services and store history in SQLite under `tmp/`.
Use a fresh thread ID for an independent conversation. Stop with Ctrl+C.

## The event stream

A minimal request against `basic.py` is:

```bash
curl -N http://127.0.0.1:7777/agui \
  -H 'Content-Type: application/json' \
  -d '{
    "threadId": "agui-readme-thread",
    "runId": "agui-readme-run",
    "state": {},
    "messages": [
      {"id": "message-1", "role": "user", "content": "Say hello in five words."}
    ],
    "tools": [],
    "context": [],
    "forwardedProps": {}
  }'
```

The stream begins with `RUN_STARTED`, emits message or capability-specific
events, and ends with `RUN_FINISHED`. Tool calls use `TOOL_CALL_*`; reasoning
uses `REASONING_*`; shared state uses `STATE_SNAPSHOT` and `STATE_DELTA`.
`threadId` becomes the Agno session ID, so later requests can continue the same
conversation.

Try the same format with `multiple_instances.py`. Ask “How does a greenhouse work?” once at `/chat/agui` and once at `/analyst/agui`. Change the thread and run IDs between requests. Compare the conversational answer with three labeled points.

For `structured_output.py`, ask “Pitch a lunar mystery” at `/structured-output/agui`. Collect the `TEXT_MESSAGE_CONTENT` deltas for one message in order. Handle `RUN_ERROR` and validate the complete text with `MoviePitch.model_validate_json(text)` before using the fields. A `RUN_FINISHED` event alone says nothing about schema validity.

For `reasoning_agent.py`, first check `http://127.0.0.1:7777/reasoning/status`.
Use `/reasoning/agui` in the request above and try “Mira arrives before Bo.
Bo arrives before Lin. Who arrives last?” Compare the sequence of event types
and the final answer. The exact events depend on the model. Stop with Ctrl+C.

## Frontend tools and backend HITL are different

These two pause patterns look similar in a UI but have different ownership:

| Pattern | Where the tool exists | Who executes it | Example |
|---|---|---|---|
| Frontend-defined tool | The client sends its schema in `RunAgentInput.tools`; there is no Python implementation on the backend. | The browser executes it and sends a trailing AG-UI tool message with the result. | `agent_with_tools.py` |
| Backend confirmation | Python registers a real `@tool(requires_confirmation=True)` implementation. | AgentOS persists the paused run; the frontend sends `{"accepted": true}` or a rejection, then AgentOS resumes and conditionally executes Python. | `human_in_the_loop.py` |

The backend pause/resume mechanics themselves (`requires_confirmation`,
`continue_run`, `@approval` records) are taught in
[`../05_human_in_the_loop/`](../05_human_in_the_loop/); this folder covers only
how AG-UI surfaces them.

For example, a CopilotKit frontend can provide `change_background` in the
request:

```json
{
  "name": "change_background",
  "description": "Change the page background to a CSS value.",
  "parameters": {
    "type": "object",
    "properties": {"background": {"type": "string"}},
    "required": ["background"]
  }
}
```

The AG-UI adapter converts that request-scoped definition into an
`external_execution` function with no server entrypoint. The first stream
returns its tool-call ID; after the browser performs the change, it sends a
trailing tool message with that ID to resume the persisted run. By contrast,
the email function in `human_in_the_loop.py` is present and executable on the
server, but cannot run until its confirmation requirement is resolved.

### Complete a confirmation

Start `human_in_the_loop.py` and point the client at `/human-in-the-loop/agui`.
Ask it to email ops@example.com with subject “Weekly update” and body “Draft
ready”. Show the proposed tool arguments before asking the user to choose.
Preserve the thread ID, original messages and assistant tool call. On the
next request use a new run ID and append a tool message with the exact
`toolCallId` from `TOOL_CALL_START`.

```json
{"id":"choice-1","role":"tool","toolCallId":"replace-with-call-id","content":"{\"accepted\":false}"}
```

Use the JSON boolean `true` only after the user explicitly approves the call.
A rejection skips the tool. An approval returns a simulated result. No mail
service is configured.

## State and media

AG-UI state is a dictionary sent with the request. `shared_state.py` snapshots
that dictionary before the run, lets `update_session_state` mutate it, emits a
JSON Patch delta after the tool call, and finishes with an authoritative
snapshot.

Media belongs in the latest user message as an AG-UI image, audio, video, or
document content part. The adapter converts URL or base64 data sources into
Agno media objects before calling the Gemini agent in `agent_with_media.py`.


To try a document, start `agent_with_media.py`. In the request above, use
`/media/agui` and replace the user message's `content` string with this array.

```json
[
  {"type": "text", "text": "What is the sample code?"},
  {"type": "document", "source": {"type": "data", "mimeType": "text/plain", "value": "UmF2ZW4gNTI="}}
]
```

The attachment contains `Raven 52`. Look for it in the streamed answer. Only
send files you are comfortable sharing with the provider.
