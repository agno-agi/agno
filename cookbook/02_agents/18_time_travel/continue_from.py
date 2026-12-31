"""Continue a completed run from three different points in its history."""

import asyncio
from typing import Literal

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses


def get_population(city: str) -> str:
    """Look up a fictional population estimate for a city."""
    return {"Paris": "2.1M", "Lagos": "15.3M", "Tokyo": "13.9M"}.get(city, "Unknown")


async def main() -> None:
    agent = Agent(
        # Each branch must use only the messages selected from the saved run.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        checkpoint="tool-batch",
        tools=[get_population],
        instructions="Use get_population for each new city and cite the sample figures.",
    )
    first = await agent.arun("What is the population of Paris?")
    first.raise_for_status()
    if not first.run_id or not first.tools:
        raise RuntimeError("Expected a saved run with a population lookup.")
    print("Original:", first.run_id, first.content)

    messages = first.messages or []
    for index, message in enumerate(messages, start=1):
        print(index, message.role, str(message.content or "")[:60])

    # Keep the first tool result using the number of messages through that result.
    after_tool = next(
        (i for i, m in enumerate(messages, start=1) if m.role == "tool"), None
    )
    if after_tool is None:
        raise RuntimeError("No tool result in the saved messages.")
    options: list[tuple[int | Literal["end", "last_user"], str]] = [
        ("end", "Compare that figure with Lagos."),
        ("last_user", "Look up Tokyo instead."),
        (after_tool, "Report just the figure for Paris."),
    ]
    for boundary, question in options:
        branch = await agent.acontinue_run(
            run_id=first.run_id,
            session_id=first.session_id,
            continue_from=boundary,
            input=question,
        )
        branch.raise_for_status()
        print("Boundary:", boundary, "Messages kept:", branch.forked_from_message_index)
        print("New run:", branch.run_id, branch.content)


if __name__ == "__main__":
    asyncio.run(main())
