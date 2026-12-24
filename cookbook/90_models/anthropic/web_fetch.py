"""Ask Claude to fetch a Wikipedia page and summarize it."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(id="claude-opus-4-5"),
        tools=[{"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": 1}],
    )

    agent.print_response(
        "Fetch https://en.wikipedia.org/wiki/Glacier_National_Park_(U.S.) "
        "and report the year the park was established and the state it is in.",
        stream=True,
    )
