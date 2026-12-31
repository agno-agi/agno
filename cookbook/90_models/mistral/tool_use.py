"""Use a local weather table to pack for a trip to two cities."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools import tool


@tool
def get_weather(city: str) -> str:
    """Look up a city in the sample forecast."""
    forecasts = {
        "Paris": "18 C, cloudy",
        "London": "14 C, rainy",
        "Tokyo": "22 C, sunny",
        "New York": "20 C, partly cloudy",
    }
    return forecasts.get(city, "No forecast available.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    from agno.models.mistral import MistralChat

    agent = Agent(model=MistralChat(id="mistral-large-latest"), tools=[get_weather])
    prompt = "Check the sample forecasts for Paris and Tokyo. What should I pack?"
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt))
    else:
        agent.print_response(prompt)
