"""Trace an asynchronous agent run with a local weather tool."""

import asyncio
from os import getenv


def get_weather(city: str) -> str:
    """Look up an example forecast without contacting a weather service."""
    if city.casefold() == "san francisco":
        return "Sample forecast for San Francisco: sunny, 72°F."
    return "No sample forecast for this city."


async def main() -> None:
    if not getenv("TRACELOOP_API_KEY") or not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set TRACELOOP_API_KEY and OPENAI_API_KEY.")

    from traceloop.sdk import Traceloop

    Traceloop.init(app_name="agno_async")

    from agno.agent import Agent

    agent = Agent(
        name="Weather Agent",
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
    )
    response = await agent.arun(
        "Use get_weather to check the sample forecast for San Francisco. "
        "What should I wear for a walk?"
    )
    response.raise_for_status()
    print("Tools called:", [call.tool_name for call in response.tools or []])
    print(response.content)


if __name__ == "__main__":
    asyncio.run(main())
