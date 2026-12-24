"""Set an ordered list of fallback models for the OpenRouter Responses API."""

from agno.agent import Agent
from agno.models.openrouter import OpenRouterResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenRouterResponses(
            id="openai/gpt-oss-20b",
            models=["openai/gpt-oss-20b", "openai/gpt-5.6-luna"],
        )
    )

    agent.print_response("Write a haiku about coding", stream=True)
