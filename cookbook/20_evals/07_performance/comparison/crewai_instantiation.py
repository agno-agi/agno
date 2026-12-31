"""Measure CrewAI agent construction with a local weather tool and no model requests."""

from typing import Literal

from agno.eval.performance import PerformanceEval
from crewai import LLM, Agent
from crewai.tools import tool


@tool("get_weather")
def get_weather(city: Literal["nyc", "sf"]):
    """Return sample weather for New York or San Francisco."""
    if city == "nyc":
        return "It might be cloudy in nyc"
    elif city == "sf":
        return "It's always sunny in sf"
    else:
        raise ValueError("Choose nyc or sf.")


tools = [get_weather]


def instantiate_agent():
    return Agent(
        llm=LLM(model="openai/gpt-6.1-terra", api_key="unused"),
        role="Weather assistant",
        goal="Be concise, reply with one sentence.",
        tools=tools,
        backstory="Answer questions about the weather.",
    )


crew_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    crew_instantiation.run(print_summary=True)
