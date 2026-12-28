"""Add a sample weather tool between two requests to the same agent."""

from agno.agent import Agent
from agno.tools import tool


@tool(stop_after_tool_call=True)
def get_weather(city: str) -> str:
    """Return the sample forecast for a city."""
    if city.casefold() == "san francisco":
        return "Sample forecast for San Francisco: foggy, 14 °C."
    return "The sample only covers San Francisco."


agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Use get_weather when it is available.
Otherwise explain that you have no forecast data. Never guess the weather.
""",
)

if __name__ == "__main__":
    question = "What is the forecast for San Francisco?"
    print("Before adding a tool")
    agent.print_response(question, stream=True)

    agent.add_tool(get_weather)
    print("After adding get_weather")
    agent.print_response(question, stream=True)
