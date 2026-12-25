"""Use one session to plan a fictional outing with an agent and a team."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team


def get_weather(city: str) -> str:
    """Return the sample forecast for the city."""
    return f"Expect sunshine in {city}."


def get_activities(city: str) -> str:
    """Return two sample activities for the city."""
    return f"In {city}, try a garden walk or a river cruise."


if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    db = InMemoryDb()
    session_id = "day-trip"
    planner = Agent(
        name="City Planner",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=db,
        tools=[get_weather],
        add_history_to_context=True,
        instructions="""\
Use the forecast tool for weather.
Summarize past suggestions from history.
""",
    )
    team = Team(
        name="Activities Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                id="guide",
                name="Tour Guide",
                model="openai:gpt-6.1-terra",
                tools=[get_activities],
                instructions="Call get_activities for the requested city.",
            )
        ],
        db=db,
        add_history_to_context=True,
        instructions="Find the city in our conversation and ask the Tour Guide for activities.",
    )

    forecast = planner.run(
        "What's the sample forecast for Tokyo?", session_id=session_id
    )
    forecast.raise_for_status()
    print("Planner:", forecast.content)

    activities = team.run("What can I do there?", session_id=session_id)
    activities.raise_for_status()
    print("Team:", activities.content)

    recap = planner.run(
        "Recap the forecast and both activities the team suggested.",
        session_id=session_id,
    )
    recap.raise_for_status()
    print("Planner:", recap.content)
