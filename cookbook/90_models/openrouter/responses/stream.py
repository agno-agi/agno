"""Stream an OpenRouter response with reasoning enabled."""

from agno.agent import Agent
from agno.models.openrouter import OpenRouterResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-oss-20b", reasoning={"enabled": True})
    )

    agent.print_response("Write a short poem about the moon", stream=True)
