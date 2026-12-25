"""Count the messages visible to a member's tool hooks."""

from typing import Any, Callable

from agno.agent import Agent
from agno.run import RunContext
from agno.team import Team
from agno.tools import FunctionCall, tool


def context_aware_hook(
    run_context: RunContext,
    function_name: str,
    function_call: Callable,
    arguments: dict[str, Any],
):
    """Observe the member's conversation before running the function."""
    print("Wrapper:", function_name, "messages:", len(run_context.messages or []))
    return function_call(**arguments)


def pre_hook(run_context: RunContext, fc: FunctionCall) -> None:
    print("Pre-hook:", fc.function.name, "messages:", len(run_context.messages or []))


@tool(pre_hook=pre_hook)
def get_weather(city: str) -> str:
    """Return a fictional weather report."""
    return f"Sample forecast for {city}: sunny, 22 C."


if __name__ == "__main__":
    weather = Agent(
        name="Weather assistant",
        id="weather",
        role="Fetch a sample forecast with get_weather.",
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
        tool_hooks=[context_aware_hook],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[weather],
        instructions="Ask the weather assistant for the sample forecast.",
    )
    result = team.run("Show the sample weather for Tokyo.")
    result.raise_for_status()
    print(result.content)
