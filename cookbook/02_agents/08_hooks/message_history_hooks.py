"""Inspect the messages available before and after a weather tool runs."""

from agno.agent import Agent
from agno.run import RunContext
from agno.tools import FunctionCall, tool


def before(run_context: RunContext, fc: FunctionCall) -> None:
    roles = [message.role for message in run_context.messages or []]
    print("Before", fc.function.name, roles)


def after(run_context: RunContext, fc: FunctionCall) -> None:
    roles = [message.role for message in run_context.messages or []]
    print("After", fc.function.name, roles, "Result:", fc.result)


@tool(pre_hook=before, post_hook=after)
def get_weather(city: str) -> str:
    """Return a sample weather report."""
    return f"Sunny and 72 F in {city}"


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[get_weather],
    instructions="""\
Use get_weather for the requested city.
Suggest what to pack based on that sample report.
""",
)

if __name__ == "__main__":
    agent.print_response("What should I pack for a day in San Francisco?", stream=True)
