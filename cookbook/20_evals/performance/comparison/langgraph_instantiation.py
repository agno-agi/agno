"""Measure LangGraph agent construction with a local weather tool and no model requests."""

from typing import Literal

from agno.eval.performance import PerformanceEval
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent


@tool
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
    return create_react_agent(
        model=ChatOpenAI(model="gpt-6.1-terra", api_key="unused"), tools=tools
    )


langgraph_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    langgraph_instantiation.run(print_summary=True)
