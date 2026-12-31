"""Measure the cost of attaching a local weather tool to an agent."""

from typing import Literal

from agno.agent import Agent
from agno.eval.performance import PerformanceEval


def get_weather(city: Literal["nyc", "sf"]) -> str:
    """Return the sample forecast for a city."""
    return {"nyc": "Cloudy", "sf": "Sunny"}[city]


def instantiate_agent():
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions="Answer in one sentence.",
        tools=[get_weather],
    )


instantiation_perf = PerformanceEval(
    name="Agent construction with a weather tool",
    func=instantiate_agent,
    num_iterations=10,
    warmup_runs=1,
    telemetry=False,
)

if __name__ == "__main__":
    instantiation_perf.run(print_summary=True)
