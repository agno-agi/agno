"""Pair a Claude beta header with its context editing configuration."""

from typing import Literal


def lookup_temperature(city: Literal["London", "Paris", "Tokyo"]) -> str:
    """Return a sample temperature for one city."""
    return {"London": "18 C", "Paris": "21 C", "Tokyo": "25 C"}[city]


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5-20250929",
            betas=["context-management-2025-06-27"],
            context_management={
                "edits": [
                    {
                        "type": "clear_tool_uses_20250919",
                        "trigger": {"type": "tool_uses", "value": 2},
                        "keep": {"type": "tool_uses", "value": 1},
                    }
                ]
            },
        ),
        tools=[lookup_temperature],
    )

    response = agent.run(
        "Call lookup_temperature separately for London, Paris and Tokyo. "
        "Which of the three cities has the highest sample temperature?"
    )
    response.raise_for_status()
    print(response.content)
