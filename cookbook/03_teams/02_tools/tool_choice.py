"""Require a specific team tool and return its result directly."""

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


@tool(stop_after_tool_call=True)
def get_city_timezone(city: str) -> str:
    """Look up a timezone identifier for a supported city."""
    zones = {
        "new york": "America/New_York",
        "london": "Europe/London",
        "tokyo": "Asia/Tokyo",
        "sydney": "Australia/Sydney",
    }
    return zones.get(city.lower(), "Unsupported city for this example")


if __name__ == "__main__":
    analyst = Agent(
        name="Operations analyst",
        model="openai:gpt-6.1-terra",
        role="Help schedule meetings across time zones.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[analyst],
        tools=[get_city_timezone],
        tool_choice={"type": "function", "name": "get_city_timezone"},
    )
    result = team.run("What is the time zone for London?")
    result.raise_for_status()
    print(result.content)
