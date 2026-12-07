"""
Inference.net Tool Use
======================

Demonstrates local function calling with Inference.net.
"""

from agno.agent import Agent
from agno.models.inference_net import InferenceNet


def get_weather(city: str) -> str:
    """Return a sample weather summary for a city."""
    return f"18C and clear in {city}"


agent = Agent(
    model=InferenceNet(id="moonshotai/kimi-k3.1-pro"),
    tools=[get_weather],
    markdown=True,
)

if __name__ == "__main__":
    agent.print_response("What is the weather in San Francisco?")
