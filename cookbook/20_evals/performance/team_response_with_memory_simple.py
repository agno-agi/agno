"""Measure peak allocations for a team response with memory updates."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval
from agno.team import Team


def get_weather(city: str) -> str:
    """Return sample weather for a trip."""
    return f"Sunny and mild in {city}."


def main():
    db = SqliteDb(db_file="tmp/evals/team_simple.db")

    weather_agent = Agent(
        name="Weather",
        role="Look up weather for a city.",
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
    )

    team = Team(
        model="openai:gpt-6.1-terra",
        members=[
            weather_agent,
        ],
        db=db,
        update_memory_on_run=True,
        add_history_to_context=True,
        instructions="Use the member tools to answer in one sentence.",
    )

    async def plan_trip():
        response = await team.arun(
            "I love hiking. What is the weather like in Seattle?", user_id=str(uuid4())
        )
        response.raise_for_status()
        print(response.content)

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
