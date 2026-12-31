"""Serve a trip planner with two A2A specialists or request a plan with --demo."""

import asyncio
import os
from argparse import ArgumentParser
from datetime import date, timedelta

from agno.agent import Agent
from agno.client.a2a import A2AClient, TaskResult
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

WEATHER_URL = os.getenv(
    "WEATHER_A2A_URL",
    "http://127.0.0.1:7782/a2a/agents/weather-agent",
)
AIRBNB_URL = os.getenv(
    "AIRBNB_A2A_URL",
    "http://127.0.0.1:7783/a2a/agents/airbnb-agent",
)
TRIP_PLANNER_URL = "http://127.0.0.1:7779/a2a/agents/trip-planner"

weather_client = A2AClient(WEATHER_URL, timeout=90)
airbnb_client = A2AClient(AIRBNB_URL, timeout=90)


def response_content(result: TaskResult, service: str) -> str:
    """Return the SDK-unwrapped content or fail with the downstream status."""
    if not result.is_completed:
        raise RuntimeError(f"{service} A2A task ended with status {result.status}")
    if not result.content.strip():
        raise RuntimeError(f"{service} A2A task returned no content")
    return result.content


async def ask_weather_agent(request: str) -> str:
    """Ask the weather specialist through A2A."""
    result = await weather_client.send_message(request)
    return response_content(result, "Weather")


async def ask_airbnb_agent(request: str) -> str:
    """Ask the Airbnb specialist through A2A."""
    result = await airbnb_client.send_message(request)
    return response_content(result, "Airbnb")


def create_app() -> FastAPI:
    db = SqliteDb(
        id="a2a-trip-planner-db",
        db_file="tmp/a2a_trip_planner.db",
    )

    trip_planner = Agent(
        id="trip-planner",
        name="Trip Planner",
        description="An orchestrator that coordinates weather and accommodation A2A Agents.",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[ask_weather_agent, ask_airbnb_agent],
        instructions="""\
Coordinate the weather and Airbnb specialists for every trip request.
Call ask_weather_agent first for the destination.
Then call ask_airbnb_agent for the requested dates and party size.
Synthesize both downstream responses into a compact trip plan.
If one specialist reports an error, identify it and use the other result.""",
    )

    agent_os = AgentOS(
        id="a2a-trip-planner-os",
        description="AgentOS orchestrating two downstream A2A specialists.",
        agents=[trip_planner],
        a2a_interface=True,
    )
    return agent_os.get_app()


async def run_demo() -> None:
    """Call the running orchestrator through its own A2A interface."""
    client = A2AClient(TRIP_PLANNER_URL, timeout=180)
    arrival = date.today() + timedelta(days=7)
    result = await client.send_message(
        f"Plan a two-night Paris trip from {arrival.isoformat()} for two adults. "
        "Check current weather and suggest two stays."
    )
    plan = response_content(result, "Trip planner")

    print(f"Task ID: {result.task_id}")
    print(f"Context ID: {result.context_id}")
    print(plan)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server")
    if parser.parse_args().demo:
        asyncio.run(run_demo())
    else:
        import uvicorn

        uvicorn.run(create_app(), host="127.0.0.1", port=7779)
