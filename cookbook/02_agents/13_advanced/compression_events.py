"""Watch an asynchronous run compress tool results before its final answer."""

import asyncio
from typing import Literal

from agno.agent import Agent
from agno.run.agent import (
    CompressionCompletedEvent,
    CompressionStartedEvent,
    RunContentEvent,
    RunErrorEvent,
)


def release_note(product: Literal["Atlas", "Beacon", "Cedar"]) -> str:
    """Read one announcement from a fictional release feed."""
    notes = {
        "Atlas": "On May 3, Atlas launched a $40 plan with 10 seats.",
        "Beacon": "On May 8, Beacon cut its 10-seat plan from $50 to $35.",
        "Cedar": "On May 9, Cedar added backups to its $45 plan for 10 seats.",
    }
    return notes[product] + (
        " The launch post also included a company history, a thank-you to beta "
        "testers and an invitation to the next community meetup."
    )


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[release_note],
        instructions="Read one release_note each for Atlas, Beacon and Cedar before answering.",
        compress_tool_results=True,
    )

    compressed = False
    async for event in agent.arun(
        "Summarize the price changes in the three May releases.",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, CompressionStartedEvent):
            print("Compressing the release notes...")
        elif isinstance(event, CompressionCompletedEvent):
            compressed = True
            print("Results compressed:", event.tool_results_compressed)
            print(
                "Characters before and after:",
                event.original_size,
                event.compressed_size,
            )
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
    print()
    if not compressed:
        print("No compression event. Check how many notes the agent read.")


if __name__ == "__main__":
    asyncio.run(main())
