"""Require a typed weather tool request and a structured answer from Claude.

The local tool returns sample data for San Francisco.
"""

from typing import Literal

from agno.tools import tool
from pydantic import BaseModel


class WeatherInfo(BaseModel):
    location: str
    temperature: int
    unit: Literal["celsius", "fahrenheit"]
    condition: str


@tool(strict=True)
def get_weather(location: str, unit: Literal["celsius", "fahrenheit"]) -> str:
    """Return a sample weather reading for the requested city and unit."""
    temperature = 72 if unit == "fahrenheit" else 22
    return f"{location} sample: {temperature} degrees {unit}, sunny."


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-5-20250929"),
        tools=[get_weather],
        output_schema=WeatherInfo,
        instructions="Use the weather tool for the sample reading.",
    )
    response = agent.run("What is the sample weather in San Francisco in Celsius?")
    response.raise_for_status()
    if not isinstance(response.content, WeatherInfo):
        raise ValueError("Claude did not return a valid weather reading.")
    print("Sample weather")
    print(response.content.model_dump_json(indent=2))
