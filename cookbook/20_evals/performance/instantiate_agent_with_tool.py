"""Measure the cost of attaching a local weather tool to an agent."""

from typing import Literal

from agno.agent import Agent
from agno.eval.performance import PerformanceEval


def get_weather(city: Literal["nyc", "sf"]):
    """Use this to get weather information."""
    if city == "nyc":
        return "It might be cloudy in nyc"
    elif city == "sf":
        return "It's always sunny in sf"


tools = [get_weather]


def instantiate_agent():
    return Agent(model="openai:gpt-6.1-terra", tools=tools)  # type: ignore


instantiation_perf = PerformanceEval(
    name="Agent Instantiation",
    func=instantiate_agent,
    num_iterations=10,
    warmup_runs=1,
    telemetry=False,
)

if __name__ == "__main__":
    instantiation_perf.run(print_summary=True)
