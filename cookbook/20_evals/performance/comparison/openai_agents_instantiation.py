"""Measure OpenAI Agents SDK agent construction with a local weather tool and no model requests."""

from typing import Literal

from agno.eval.performance import PerformanceEval

try:
    from agents import Agent, function_tool
except ImportError:
    raise ImportError(
        "OpenAI agents not installed. Please install it using `uv pip install openai-agents`."
    )


def get_weather(city: Literal["nyc", "sf"]):
    """Return sample weather for New York or San Francisco."""
    if city == "nyc":
        return "It might be cloudy in nyc"
    elif city == "sf":
        return "It's always sunny in sf"
    else:
        raise ValueError("Choose nyc or sf.")


def instantiate_agent():
    return Agent(
        name="Weather assistant",
        instructions="Answer in one sentence.",
        model="gpt-6.1-terra",
        tools=[function_tool(get_weather)],
    )


openai_agents_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    openai_agents_instantiation.run(print_summary=True)
