"""Choose a different backup for a rate limit, a long prompt or a service outage."""

from agno.agent import Agent
from agno.models.fallback import FallbackConfig

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        fallback_config=FallbackConfig(
            on_rate_limit=["openai:gpt-5.4-mini", "anthropic:claude-sonnet-4-6"],
            on_context_overflow=["anthropic:claude-sonnet-4-6"],
            on_error=["anthropic:claude-haiku-4-5"],
        ),
    )
    result = agent.run(
        "Extract the decisions from these notes. We chose Room 8 and confirmed "
        "a 10 AM start. Lunch is still under discussion."
    )
    result.raise_for_status()
    print(result.content)
