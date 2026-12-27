"""Watch a tool call and the answer it produces as the agent streams."""

import asyncio

from agno.agent import Agent
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
    RunStartedEvent,
    ToolCallCompletedEvent,
    ToolCallErrorEvent,
    ToolCallStartedEvent,
)


def sample_price(symbol: str) -> str:
    """Return a fictional price for the sample ticker."""
    return "$42.00" if symbol == "DEMO" else "Unknown symbol"


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[sample_price],
        instructions="Look up the price with sample_price before answering.",
    )
    async for event in agent.arun(
        "What is the sample price of DEMO?", stream=True, stream_events=True
    ):
        if isinstance(event, RunStartedEvent):
            print(event.event, event.run_id)
        elif isinstance(event, ToolCallStartedEvent) and event.tool:
            print(event.event, event.tool.tool_name, event.tool.tool_args)
        elif isinstance(event, ToolCallCompletedEvent) and event.tool:
            print(event.event, event.tool.result)
        elif isinstance(event, ToolCallErrorEvent):
            raise RuntimeError(event.error)
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunCancelledEvent):
            raise RuntimeError(event.reason or "Run cancelled.")
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        elif isinstance(event, RunCompletedEvent):
            print("\n" + event.event)


if __name__ == "__main__":
    asyncio.run(main())
