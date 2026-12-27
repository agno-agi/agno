"""Try two different forecasts while keeping the original in the same session."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses


def get_weather(city: str) -> str:
    """Return a sample forecast for one city."""
    return {
        "Paris": "Cloudy, 14 C",
        "Tokyo": "Sunny, 22 C",
        "Lagos": "Hot, 31 C",
    }.get(city, "Unknown")


async def main() -> None:
    agent = Agent(
        # Read the chosen history from SQLite without a provider response chain.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        checkpoint="tool-batch",
        tools=[get_weather],
        instructions="Use get_weather to look up the requested city.",
    )
    original = await agent.arun("What is the forecast for Paris?")
    original.raise_for_status()
    if not original.run_id:
        raise RuntimeError("The original run has no ID.")
    print("Original:", original.run_id, original.content)

    for city in ("Tokyo", "Lagos"):
        branch = await agent.acontinue_run(
            run_id=original.run_id,
            session_id=original.session_id,
            fork=True,
            continue_from="last_user",
            input=f"Look up {city} instead.",
        )
        branch.raise_for_status()
        print(city, branch.run_id, "from", branch.forked_from_run_id)
        print(branch.content)

    session = await agent.aget_session(session_id=original.session_id)
    if session:
        print("Runs in this session:", len(session.runs or []))


if __name__ == "__main__":
    asyncio.run(main())
