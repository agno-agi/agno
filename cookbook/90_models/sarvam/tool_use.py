"""Call a local sample weather function from Sarvam."""

from agno.agent import Agent
from agno.models.sarvam import Sarvam


def get_weather(city: str) -> str:
    """Return an illustrative forecast for the requested city."""
    return f"Sample forecast for {city}: sunny, 24 degrees Celsius."


if __name__ == "__main__":
    agent = Agent(model=Sarvam(id="sarvam-105b"), tools=[get_weather])
    prompt = "Use the sample weather tool to check the forecast in Paris."
    result = agent.run(prompt)
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The model skipped the weather tool.")
    print(result.content)
