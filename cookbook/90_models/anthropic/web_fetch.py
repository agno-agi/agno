"""Ask Claude to fetch a Wikipedia page and summarize it."""

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    agent = Agent(
        model=Claude(id="claude-opus-4-5"),
        tools=[{"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 5}],
    )

    agent.print_response(
        "Tell me more about https://en.wikipedia.org/wiki/Glacier_National_Park_(U.S.)",
        stream=True,
    )
