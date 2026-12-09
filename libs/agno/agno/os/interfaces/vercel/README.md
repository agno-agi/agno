# Vercel AI SDK stream translation

Translate Agent and Team run events into plain dictionaries following the
[AI SDK v5 UI message stream protocol](https://ai-sdk.dev/v5/docs/ai-sdk-ui/stream-protocol).
The translator uses no HTTP framework APIs, AG-UI types or additional pip extras.
Importing it through `agno.os` currently requires the existing AgentOS dependencies.

This is the first milestone of the native AgentOS interface requested in
[#2978](https://github.com/agno-agi/agno/issues/2978) and
[#4766](https://github.com/agno-agi/agno/issues/4766). HTTP routes, member activity,
tool approvals and the Next.js cookbook are planned for subsequent milestones.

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
pytest libs/agno/tests/unit/os/interfaces/test_vercel_stream.py
```

Tests cover exact sequences for sync and async Agent and Team streams, reasoning,
sequential and parallel tools, tool errors, run errors, missing terminal events,
custom payloads, content extraction, duplicate events and SSE framing.
