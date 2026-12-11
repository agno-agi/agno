"""
UncensoredLabs Tool Use
=======================

Cookbook example for UncensoredLabs with function calling.
"""

from agno.agent import Agent
from agno.models.uncensoredlabs import UncensoredLabs


def get_weather(city: str) -> str:
    """Return a brief weather summary for the requested city."""
    return f"Clear skies and 22C in {city}."


agent = Agent(
    model=UncensoredLabs(id="deepseek-v4.1-flash-fast"),
    tools=[get_weather],
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response("What is the weather in Tokyo?", stream=True)
