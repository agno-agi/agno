"""Return a decorated tool's answer directly to the user."""

from agno.agent import Agent
from agno.tools import tool


@tool(stop_after_tool_call=True)
def lookup_gate() -> str:
    """Look up the departure gate for the sample flight."""
    return "Flight AC102 departs from gate B12."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[lookup_gate],
        tool_choice="required",
    )
    agent.print_response("Which gate should I go to for flight AC102?")
