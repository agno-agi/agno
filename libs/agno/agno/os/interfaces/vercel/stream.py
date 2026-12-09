import json
from collections.abc import Iterator
from typing import Any, AsyncIterator, Dict, Optional, Union

from agno.os.interfaces.vercel.handlers import process_event
from agno.os.interfaces.vercel.state import StreamState
from agno.run.agent import RunCompletedEvent, RunOutputEvent
from agno.run.team import TeamRunOutputEvent


def stream_agno_response_as_ui_message_parts(
    response_stream: Iterator[Union[RunOutputEvent, TeamRunOutputEvent]],
    message_id: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """Translate a run to UI message parts, synthesizing completion at exhaustion."""
    state = StreamState(message_id=message_id)
    for chunk in response_stream:
        yield from process_event(chunk, state)
    yield from process_event(RunCompletedEvent(), state)


async def async_stream_agno_response_as_ui_message_parts(
    response_stream: AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent]],
    message_id: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """Translate an async run to UI message parts, synthesizing completion at exhaustion."""
    state = StreamState(message_id=message_id)
    async for chunk in response_stream:
        for part in process_event(chunk, state):
            yield part
    for part in process_event(RunCompletedEvent(), state):
        yield part


def sse_encode(part: Optional[Dict[str, Any]] = None) -> str:
    """Encode one UI message part as SSE, or the final [DONE] marker when omitted."""
    data = json.dumps(part, ensure_ascii=False, separators=(",", ":"), default=str) if part is not None else "[DONE]"
    return f"data: {data}\n\n"
