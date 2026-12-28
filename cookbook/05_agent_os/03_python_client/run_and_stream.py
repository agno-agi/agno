"""Ask the assistant to split a bill. Try --stream to follow the calculation.

Start _server.py with OPENAI_API_KEY in another terminal.
"""

import argparse
import asyncio

from agno.client import AgentOSClient
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
    RunStartedEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)

BASE_URL = "http://127.0.0.1:7778"
AGENT_ID = "assistant"


async def main(stream: bool) -> None:
    client = AgentOSClient(base_url=BASE_URL)
    question = "Use the calculator to divide a $126 lunch bill among 6 people. What does each owe?"

    if not stream:
        response = await client.run_agent(agent_id=AGENT_ID, message=question)
        response.raise_for_status()
        print(response.content)
        return

    # Finish reading the stream so the HTTP connection closes cleanly.
    completed = False
    error = None
    async for event in client.run_agent_stream(agent_id=AGENT_ID, message=question):
        if isinstance(event, RunStartedEvent):
            print(f"Run started: {event.run_id}")
        elif isinstance(event, ToolCallStartedEvent):
            tool_name = event.tool.tool_name if event.tool else "unknown"
            print(f"\nTool started: {tool_name}")
        elif isinstance(event, ToolCallCompletedEvent):
            tool_name = event.tool.tool_name if event.tool else "unknown"
            print(f"Tool completed: {tool_name}")
        elif isinstance(event, RunContentEvent) and event.content is not None:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunCancelledEvent):
            error = "Run cancelled."
        elif isinstance(event, RunCompletedEvent):
            completed = True
        elif isinstance(event, RunErrorEvent):
            error = event.content or "Agent run failed."

    print()
    if error:
        raise RuntimeError(error)
    if not completed:
        raise RuntimeError("The stream ended without a final result.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream",
        action="store_true",
        help="Print tool and text events as they arrive.",
    )
    asyncio.run(main(parser.parse_args().stream))
