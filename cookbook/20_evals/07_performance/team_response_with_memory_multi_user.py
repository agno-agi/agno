"""Measure allocations while two users ask a travel team for advice concurrently."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval
from agno.team import Team


def get_weather(city: str) -> str:
    """Return sample weather for a trip."""
    return f"Sunny and mild in {city}."


def get_activities(city: str) -> str:
    """Return sample activities for a trip."""
    return f"Try cycling or a walking tour in {city}."


def main():
    db = SqliteDb(db_file="tmp/evals/team_multi_user.db")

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
        instructions="Use the member tools to answer in one sentence.",
    )

    async def plan_for_user(city: str):
        response = await team.arun(
            f"I love cycling. What weather and activities can I expect in {city}?",
            user_id=str(uuid4()),
            session_id=str(uuid4()),
        )
        response.raise_for_status()
        print(city, response.content)

    async def plan_trip():
        await asyncio.gather(plan_for_user("Boston"), plan_for_user("Seattle"))

    evaluation = PerformanceEval(
        telemetry=False,
        name="Travel team memory",
        func=plan_trip,
        num_iterations=1,
        warmup_runs=0,
        measure_runtime=False,
    )

    asyncio.run(evaluation.arun(print_results=True, print_summary=True))


if __name__ == "__main__":
    main()
