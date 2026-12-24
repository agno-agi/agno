"""Measure PydanticAI agent construction with a local weather tool and no model requests."""

from typing import Literal

from agno.eval.performance import PerformanceEval
from pydantic_ai import Agent
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.providers.openai import OpenAIProvider


def instantiate_agent():
    agent = Agent(
        OpenAIResponsesModel(
            "gpt-6.1-terra", provider=OpenAIProvider(api_key="unused")
        ),
        system_prompt="Be concise, reply with one sentence.",
    )

    # Tool definition remains scoped to agent construction by design.
    @agent.tool_plain
    def get_weather(city: Literal["nyc", "sf"]):
        """Return sample weather for New York or San Francisco."""
        if city == "nyc":
            return "It might be cloudy in nyc"
        elif city == "sf":
            return "It's always sunny in sf"
        else:
            raise ValueError("Choose nyc or sf.")

    return agent


pydantic_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    pydantic_instantiation.run(print_summary=True)
