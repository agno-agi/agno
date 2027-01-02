# Vercel AI SDK interface

Translate Agent and Team run events into plain dictionaries following the
[AI SDK v5 UI message stream protocol](https://ai-sdk.dev/v5/docs/ai-sdk-ui/stream-protocol).
The translator uses no HTTP framework APIs, AG-UI types or additional pip extras.
Importing it through `agno.os` currently requires the existing AgentOS dependencies.

This implements the translator and HTTP interface requested in
[#2978](https://github.com/agno-agi/agno/issues/2978) and
[#4766](https://github.com/agno-agi/agno/issues/4766). Member activity and paused tool continuation are supported. A runnable
[Next.js cookbook](../../../../../../cookbook/05_agent_os/33_vercel_ai_sdk/README.md)
includes Agent, Team, reasoning, tools and confirmation examples with useChat
and AI Elements.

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
Paused tool continuation requires a local Agent or Team with a database; remote
continuation and stream reconnection are not supported.

## Teams and tool continuation

Interleaved member runs, including nested teams, emit `data-agno-member` with
`transient: true`. Use `useChat`'s `onData` callback to track activity; transient
parts are not stored in message history. The `data` object contains `agent_id`,
`agent_name`, `run_id` and `status` (`started`, `content`, `reasoning`,
`tool-started`, `tool-completed`, `tool-error`, `completed`, `error`, `cancelled`
or `paused`). Content events include `content` as text, with `output_schema`
models rendered as JSON text; tool events include `tool`.
Leader text and reasoning remain normal message parts. Member completion and
errors do not finish the leader message.

Configure tools with Agno's `requires_confirmation=True` or
`external_execution=True`. At a pause the tool remains unresolved in the UI.
After the client supplies a result with `addToolOutput`, submit the updated
messages to `/chat` using the same chat `id`. See the
[AI SDK tool usage guide](https://ai-sdk.dev/v5/docs/ai-sdk-ui/chatbot-tool-usage)
for the client callback and automatic submission options. Configure
`sendAutomaticallyWhen: lastAssistantMessageIsCompleteWithToolCalls` to submit
automatically, or submit explicitly. The trailing assistant message must include
completed `tool-<name>` or `dynamic-tool` parts, for example:

```json
{
  "id": "chat-session-1",
  "messages": [{
    "id": "assistant-1",
    "role": "assistant",
    "parts": [{
      "type": "tool-send_email",
      "toolCallId": "call-1",
      "state": "output-available",
      "output": {"accepted": true}
    }]
  }]
}
```

For confirmation, use `{"accepted": true}` or `{"accepted": false, "note": "reason"}`.
External execution accepts a string result or a JSON value, which is serialized
for Agno. Failed execution uses `state: "output-error"` and `errorText`.
User input and feedback results use `{"values": {...}}` and
`{"selections": {"question": ["label"]}}`, matching Agno's requirement payloads.
The frontend decides which controls to show for its configured tools.

The server matches tool call IDs against a stored paused run and continues that
run without replaying user input. Continuations reuse the trailing assistant
message ID so tool updates stay in the same useChat message. All outstanding
requirements must be answered; partial or unmatched answers produce an error
part and leave the stored run
unchanged. Completed tool parts in older messages are ignored when a new user
message follows. Session ownership and pending admin approvals are checked before
streaming; pending required admin approvals return HTTP 403 unless the caller has
approval write access. Requirement resolution, durable continuation admission and
stream status cleanup share the same implementation as AG-UI. No AG-UI package
is required by the Vercel interface.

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
SSE encoding converts non-JSON values in custom or tool payloads to strings.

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
- `RunPaused` / `TeamRunPaused`: emit unresolved tools as `tool-input-available`
  without an output, then close the stream. Requirements are also inspected when
  the event does not include a tools list.
- Completion, cancellation, pause or natural exhaustion: closes open parts,
  emits `finish-step` and `finish`. Exhaustion synthesizes `RunCompletedEvent`.

Team event names use the same mapping after removing their `Team` prefix.
Unsupported events are ignored. Events after the first terminal event are
ignored, so `finish` is emitted once. Stream iterator exceptions propagate to the
caller. Member events with a parent run ID use the activity mapping below.

## Validation

```bash
source .venv/bin/activate
pytest libs/agno/tests/unit/os/interfaces/test_vercel_stream.py libs/agno/tests/unit/os/interfaces/test_vercel_router.py libs/agno/tests/unit/os/interfaces/test_vercel_hitl.py
```

Tests cover exact sequences for sync and async Agent and Team streams, reasoning,
sequential and parallel tools, tool errors, run errors, missing terminal events,
custom payloads, content extraction, duplicate events and SSE framing.

Offline HTTP tests also cover real Agent and Team pauses, confirmation acceptance
and rejection, external tool results, partial answers and pending admin approvals.
