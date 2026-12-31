"""Track memory growth while a team combines forecasts and activities across two turns."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval
from agno.team import Team
from agno.tools.reasoning import ReasoningTools


def get_weather(city: str) -> str:
    """Return a sample forecast for a trip."""
    return f"{city}: Sunny until noon, showers from 1 pm to 5 pm and clear skies after 6 pm."


def get_activities(city: str) -> str:
    """Return a sample activity schedule for a trip."""
    return f"{city}: Outdoor walking tour at 10 am or 2 pm. Indoor exhibits open noon to 5 pm."


def main():
    db = SqliteDb(db_file="tmp/evals/team_and_reasoning.db")

    weather_agent = Agent(
        name="Weather",
        role="Look up weather for a city.",
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
    )

    activities_agent = Agent(
        name="Activities",
        role="Look up activities for a city.",
        model="openai:gpt-6.1-terra",
        tools=[get_activities],
    )

    team = Team(
        model="openai:gpt-6.1-terra",
        members=[weather_agent, activities_agent],
        db=db,
        update_memory_on_run=True,
        add_history_to_context=True,
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
    Collect the forecast and the available activities.
    Use the reasoning tools to compare the options before recommending an itinerary.
    Keep your recommendation brief.
    """,
    )

    async def plan_trip():
        user_id = str(uuid4())
        session_id = str(uuid4())
        introduction = await team.arun(
            "I like walking tours and museums. I'm visiting Boston.",
            user_id=user_id,
            session_id=session_id,
        )
        introduction.raise_for_status()
        response = await team.arun(
            "Plan a day there around the weather and my interests.",
            user_id=user_id,
            session_id=session_id,
        )
        response.raise_for_status()
        print(response.content)

    evaluation = PerformanceEval(
        telemetry=False,
        name="Travel team memory",
        func=plan_trip,
        num_iterations=2,
        warmup_runs=0,
        measure_runtime=False,
        memory_growth_tracking=True,
        top_n_memory_allocations=10,
    )

    asyncio.run(evaluation.arun(print_results=True, print_summary=True))


if __name__ == "__main__":
    main()
