# Vercel AI SDK interface

Translate Agent and Team run events into plain dictionaries following the
[AI SDK v5 UI message stream protocol](https://ai-sdk.dev/v5/docs/ai-sdk-ui/stream-protocol).
The translator uses no HTTP framework APIs, AG-UI types or additional pip extras.
Importing it through `agno.os` currently requires the existing AgentOS dependencies.

This implements the translator and HTTP interface requested in
[#2978](https://github.com/agno-agi/agno/issues/2978) and
[#4766](https://github.com/agno-agi/agno/issues/4766). Member activity,
tool approvals and the Next.js cookbook are planned for subsequent milestones.

## AgentOS endpoint

Install the existing AgentOS dependencies with `pip install "agno[os]"`. No Vercel
extra or AG-UI dependency is needed.

```python
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.vercel import VercelAISDK

agent = Agent(model=OpenAIResponses(id="gpt-5.6-luna"))
agent_os = AgentOS(agents=[agent], interfaces=[VercelAISDK(agent=agent)])
app = agent_os.get_app()
# Serve app with uvicorn on port 7777.
```

Use `team=team` to expose a Team instead. `prefix="/vercel"` mounts
`POST /vercel/chat` and `GET /vercel/status`. `tags` customizes OpenAPI tags.
When both agent and team are provided, the agent is used.

Connect AI SDK v5 `useChat` with
`new DefaultChatTransport({ api: "http://localhost:7777/chat" })`.
The POST body uses UI messages:

```json
{
  "id": "chat-session-1",
  "trigger": "submit-message",
  "messages": [
    {"id": "user-1", "role": "user", "parts": [{"type": "text", "text": "Hello"}]}
  ]
}
```

Only the last user message is sent as run input. Text parts are joined with
newlines; file parts (`type: "file"`, `mediaType`, `url`, optional `filename`)
become Agno Images or Files. URLs can be HTTP(S) or inline data URLs. HTTP URLs
are passed through without fetching in the router; malformed inline data is
rejected with 422. Unsupported File MIME types use Agno's default MIME handling.

The chat `id` is the Agno session ID. Configure a database and
`add_history_to_context=True` on the entity to retain and use prior turns;
client history is not replayed. Optional `session_state` and `dependencies`
objects supply run context. Optional `user_id` is for anonymous attribution;
authenticated requests always use the server-resolved identity. Remote entities
receive these fields on the wire instead of an in-process RunContext.

Run scopes follow AgentOS conventions (`agents:run` or `teams:run`, with explicit
resource scopes for built-in entities). Session ownership is checked before the
stream opens; another user's session returns 404, matching AgentOS's shared
ownership guard. The response uses SSE with
`x-vercel-ai-ui-message-stream: v1` and ends in `data: [DONE]`. Run failures become
error parts and close the open message parts before finishing.

For a browser on another origin, configure AgentOS `cors_allowed_origins` for
that frontend origin, for example `["http://localhost:3000"]`. Authorization is
handled by the existing AgentOS middleware. This interface does not override
CORS policy with wildcard response headers.

Known limits: only the latest user turn is executed, including requests with
`trigger: "regenerate-message"`; this does not roll back stored session history.
Assistant tool results do not resume paused runs yet. Member activity, stream
reconnection and a runnable frontend are not included in this milestone.

## Usage

```python
from agno.os.interfaces.vercel import (
    sse_encode,
    stream_agno_response_as_ui_message_parts,
)
from agno.run.agent import RunContentEvent

# Replace this iterator with agent.run(..., stream=True, stream_events=True).
events = iter([RunContentEvent(content="Hello")])
for part in stream_agno_response_as_ui_message_parts(events, message_id="reply-1"):
    print(sse_encode(part), end="")
print(sse_encode(), end="")  # Final data: [DONE] marker
```

For async runs, use `async_stream_agno_response_as_ui_message_parts` with
`async for`. Both functions yield dictionaries, not SSE strings. Call
`sse_encode(part)` for each dictionary and `sse_encode()` once after exhaustion.
The message ID defaults to the first event's run ID, or a generated UUID.

## Event mapping

- `RunStarted`: `start` with `messageId`, then `start-step`.
- `RunContent`: `text-start` and `text-delta`, using the latest assistant message
  when present, otherwise the event content. Empty content emits no text part.
- `ReasoningStarted`, `ReasoningContentDelta`, `ReasoningStep`,
  `ReasoningCompleted`: balanced `reasoning-start`, `reasoning-delta`,
  `reasoning-end` parts. Structured reasoning steps include their title,
  reasoning, action, result and confidence when present.
- `ToolCallStarted`: closes text and reasoning, emits `finish-step`, `start-step`,
  `tool-input-start` and `tool-input-available`. Arguments are supplied whole.
- `ToolCallCompleted`: `tool-output-available` with the original result.
- `ToolCallError`, or a completed tool flagged as failed: `tool-output-error`.
- `CustomEvent`: `data-agno-custom` with the serialized event.
- `RunError`: closes open parts, emits `error`, `finish-step` and `finish`.
- Completion, cancellation, pause or natural exhaustion: closes open parts,
  emits `finish-step` and `finish`. Exhaustion synthesizes `RunCompletedEvent`.

Team event names use the same mapping after removing their `Team` prefix.
Unsupported events are ignored. Events after the first terminal event are
ignored, so `finish` is emitted once. Stream iterator exceptions propagate to the
caller. Paused tool details and interleaved member runs are not yet supported.

## Validation

```bash
source .venv/bin/activate
pytest libs/agno/tests/unit/os/interfaces/test_vercel_stream.py libs/agno/tests/unit/os/interfaces/test_vercel_router.py
```

Tests cover exact sequences for sync and async Agent and Team streams, reasoning,
sequential and parallel tools, tool errors, run errors, missing terminal events,
custom payloads, content extraction, duplicate events and SSE framing.
