"""Set an ordered list of fallback models for the OpenRouter Responses API."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openrouter import OpenRouterResponses

    agent = Agent(
        model=OpenRouterResponses(
            id="openai/gpt-oss-20b",
            models=["openai/gpt-oss-120b", "openai/gpt-5.6-luna"],
        )
    )

    agent.print_response(
        "Write a haiku about fixing a bug before breakfast.", stream=True
    )
