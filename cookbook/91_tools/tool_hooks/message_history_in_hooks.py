"""Inspect the current run's message count before and after a tool call."""

from agno.agent import Agent
from agno.run.base import RunContext
from agno.tools import FunctionCall, tool


def pre_hook(run_context: RunContext, fc: FunctionCall) -> None:
    print(f"Before {fc.function.name}: {len(run_context.messages or [])} messages")


def post_hook(run_context: RunContext, fc: FunctionCall) -> None:
    print(f"After {fc.function.name}: {len(run_context.messages or [])} messages")
    print("Tool result:", fc.result)


@tool(pre_hook=pre_hook, post_hook=post_hook)
def get_weather(city: str) -> str:
    """Return a fictional forecast for the requested city."""
    return f"Sunny, 72 F in {city}"


if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra", tools=[get_weather])
    result = agent.run("Use get_weather to show the sample forecast for San Francisco.")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the weather tool.")
    print(result.content)
