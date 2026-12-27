"""Ask a team to compare this week's ticket count with the previous week."""

import asyncio

from agno.agent import Agent
from agno.team import Team


async def ticket_count(week: str) -> int:
    """Read the ticket count for 'this' or 'last' week."""
    return {"this": 36, "last": 48}[week]


if __name__ == "__main__":
    analyst = Agent(
        id="analyst",
        name="Support analyst",
        role="Look up ticket counts.",
        model="openai:gpt-6.1-terra",
        tools=[ticket_count],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[analyst],
        instructions="""\
Ask the analyst for both weekly counts.
Show the difference in tickets and the percentage change from last week.
""",
    )
    asyncio.run(
        team.aprint_response(
            "How did our support volume change this week?", stream=True
        )
    )
