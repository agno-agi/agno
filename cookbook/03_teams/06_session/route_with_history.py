"""Route a follow-up to a different specialist who needs the same city."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.team import Team, TeamMode


def get_weather(city: str) -> str:
    """Return a sample forecast for a city."""
    return f"{city} has a rainy morning and a clear afternoon."


def get_activities(city: str) -> str:
    """Return sample activities in the requested city."""
    if city.casefold() == "tokyo":
        return "Visit the Tokyo National Museum and stroll through Ueno Park."
    return f"Explore a local museum and a park in {city}."


if __name__ == "__main__":
    weather = Agent(
        name="Weather",
        id="weather",
        model="openai:gpt-6.1-terra",
        role="Use get_weather for the forecast.",
        tools=[get_weather],
    )
    guide = Agent(
        name="Guide",
        id="guide",
        model="openai:gpt-6.1-terra",
        role="Use get_activities to plan the day around the forecast.",
        tools=[get_activities],
    )
    team = Team(
        name="City guide",
        # Replay local history without continuing a stored provider response.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        mode=TeamMode.route,
        members=[weather, guide],
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        instructions="""\
Route weather questions to Weather and activity requests to Guide.
Give the guide the city and forecast from the conversation.
""",
    )
    session_id = "day-trip"
    team.print_response(
        "What is the forecast for Tokyo?", session_id=session_id, stream=True
    )
    team.print_response(
        "What should I do there in the morning and afternoon?",
        session_id=session_id,
        stream=True,
    )
