"""
BF16 Tool Use
=============

Give the agent a deterministic local tool and verify function calling.
"""

from agno.agent import Agent
from agno.models.bf16 import BF16


def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f"The weather in {city} is sunny and 24C."


agent = Agent(
    model=BF16(id="deepseek/deepseek-v4.1-flash-uncensored"),
    tools=[get_weather],
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response("What is the weather in Tokyo?")
