"""
IteraCompute Tool Use
=====================

Give an IteraCompute-backed agent a local weather tool.
"""

from agno.agent import Agent
from agno.models.iteracompute import IteraCompute


def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f"The weather in {city} is sunny and 24C."


agent = Agent(
    model=IteraCompute(id="deepseek/deepseek-v4.1-flash"),
    tools=[get_weather],
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response("What is the weather in Paris?")
