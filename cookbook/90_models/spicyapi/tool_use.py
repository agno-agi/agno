"""
SpicyAPI Tool Use
=================

Give a SpicyAPI-backed agent a local Python tool.
"""

from agno.agent import Agent
from agno.models.spicyapi import SpicyAPI


def get_weather(city: str) -> str:
    """Return a sample weather string for a city."""
    return f"The weather in {city} is clear and 21C."


agent = Agent(
    model=SpicyAPI(id="deepseek/v4.1-flash/chat"),
    tools=[get_weather],
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response("What is the weather in Tokyo?")
