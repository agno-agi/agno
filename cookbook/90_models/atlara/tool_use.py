"""
Atlara Tool Use
===============

Cookbook example for `atlara/tool_use.py`.
"""

from agno.agent import Agent
from agno.models.atlara import Atlara

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


def get_weather(city: str) -> str:
    """Get the current weather for a city.

    Args:
        city: The name of the city.
    """
    return f"It is 18 degrees and sunny in {city}."


agent = Agent(
    model=Atlara(id="DeepSeek-V4.1-Flash"),
    tools=[get_weather],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response("What's the weather in Paris?", stream=True)
