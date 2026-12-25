"""Compare a blocked, optional and required lookup for the same forecast."""

from agno.agent import Agent
from agno.tools import tool


# Return the forecast directly so a forced lookup only needs one model request.
@tool(stop_after_tool_call=True)
def get_weather(city: str) -> str:
    """Return the sample forecast for San Francisco."""
    if city == "San Francisco":
        return "Clear, 72 degrees Fahrenheit."
    return "No sample forecast available."


if __name__ == "__main__":
    blocked = Agent(
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
        tool_choice="none",
    )
    optional = Agent(
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
        tool_choice="auto",
        tool_call_limit=1,
    )
    required = Agent(
        model="openai:gpt-6.1-terra",
        tools=[get_weather],
        tool_choice={"type": "function", "name": "get_weather"},
        tool_call_limit=1,
    )

    for agent in (blocked, optional, required):
        result = agent.run(
            "What is the sample forecast for San Francisco? "
            "If you cannot look it up, say so."
        )
        result.raise_for_status()
        print("Tool choice:", agent.tool_choice)
        print("Tools called:", [call.tool_name for call in result.tools or []])
        print(result.content)
