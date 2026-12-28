"""Measure AutoGen agent construction with a local weather tool and no model requests."""

from typing import Literal

from agno.eval.performance import PerformanceEval
from autogen_agentchat.agents import AssistantAgent
from autogen_ext.models.openai import OpenAIChatCompletionClient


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
    return AssistantAgent(
        name="assistant",
        model_client=OpenAIChatCompletionClient(
            model="gpt-6.1-terra",
            api_key="unused",
            model_info={
                "vision": False,
                "function_calling": True,
                "json_output": False,
                "family": "gpt-6.1-terra",
                "structured_output": True,
            },
        ),
        tools=tools,
    )


autogen_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    autogen_instantiation.run(print_summary=True)
