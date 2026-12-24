"""Disconnect from an agent stream and resume from the last event index."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import cast

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.os.event_streams import get_event_stream
from agno.run.base import RunStatus


async def main() -> None:
    agent = Agent(model="openai:gpt-6.1-terra", db=InMemoryDb())
    session_id = "museum-tour"
    # Background streams deliver server-sent events (SSE) as text.
    stream = cast(
        AsyncGenerator[str, None],
        agent.arun(
            "Write a six-line tour of a space museum, one exhibit per line.",
            background=True,
            stream=True,
            stream_events=True,
            session_id=session_id,
        ),
    )
    run_id = None
    cursor = -1
    received = 0
    async with aclosing(stream):
        async for frame in stream:
            data = [
                line[5:].strip()
                for line in frame.splitlines()
                if line.startswith("data:")
            ]
            if not data:
                continue  # Keepalive comments have no event index.
            event = json.loads("\n".join(data))
            index = event.get("event_index")
            if not isinstance(index, int) or index <= cursor:
                continue
            run_id = event.get("run_id") or run_id
            cursor = index
            received += 1
            if received == 3:
                break

    if not run_id:
        raise RuntimeError("No indexed event with a run ID was received.")
    print("Disconnected from", run_id, "at index", cursor)
    await asyncio.sleep(1)

    observer = get_event_stream()
    missed = await observer.replay(run_id, last_event_index=cursor)
    if missed:
        cursor = missed[-1][0]
    print("Replayed", len(missed), "events through index", cursor)

    # tail() also replays buffered events. Skip those already counted above.
    async for index, _ in observer.tail(run_id, last_event_index=cursor):
        if index > cursor:
            cursor = index
    print("Last observed index:", cursor)

    status = await observer.get_run_status(run_id)
    result = await agent.aget_run_output(run_id=run_id, session_id=session_id)
    if result is None:
        raise RuntimeError(f"No saved output for run {run_id}.")
    if status != RunStatus.completed or result.status != RunStatus.completed:
        raise RuntimeError(
            f"Stream {status}, saved run {result.status.value}: {result.content}"
        )
    print("Completed tour:", result.content)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=60))
