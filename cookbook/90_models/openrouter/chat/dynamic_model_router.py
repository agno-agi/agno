"""Give OpenRouter a primary chat model and two fallback models."""

from agno.agent import Agent
from agno.models.openrouter import OpenRouter

if __name__ == "__main__":
    agent = Agent(
        model=OpenRouter(
            id="anthropic/claude-sonnet-4",
            models=["deepseek/deepseek-r1", "openai/gpt-5.6-luna"],
        )
    )

    agent.print_response(
        "Write a short poem about resilience and backup plans", stream=True
    )
