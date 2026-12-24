"""Combine high reasoning effort with DuckDuckGo search using OpenRouter Responses."""

from agno.agent import Agent
from agno.models.openrouter import OpenRouterResponses
from agno.tools.duckduckgo import DuckDuckGoTools

if __name__ == "__main__":
    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-5.6-luna", reasoning_effort="high"),
        tools=[DuckDuckGoTools()],
    )

    agent.print_response("What is the latest news about AI?", stream=True)
