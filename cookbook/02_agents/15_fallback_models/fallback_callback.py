"""Report a successful fallback after the stream finishes."""

from agno.agent import Agent
from agno.models.fallback import FallbackConfig


def on_fallback(
    primary_model_id: str, fallback_model_id: str, error: Exception
) -> None:
    print(primary_model_id, "failed with", type(error).__name__)
    print("Backup model", fallback_model_id)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        fallback_config=FallbackConfig(
            on_error=["anthropic:claude-sonnet-4-6"],
            callback=on_fallback,
        ),
    )
    agent.print_response(
        "Write a one-line reminder for a 10 AM workshop in Room 8.", stream=True
    )
