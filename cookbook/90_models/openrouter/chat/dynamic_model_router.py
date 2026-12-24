"""Give OpenRouter a primary chat model and two fallback models."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.openrouter import OpenRouter

    agent = Agent(
        model=OpenRouter(
            id="openai/gpt-oss-120b",
            models=["openai/gpt-oss-20b", "deepseek/deepseek-r1"],
        )
    )

    agent.print_response(
        "Write a four-line poem about a backup plan that saved the day.", stream=True
    )
