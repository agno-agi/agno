"""Use Claude's built-in web search and inspect server-side tool usage."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        tools=[
            {
                "type": "web_search_20250305",
                "name": "web_search",
                "max_uses": 2,
                "allowed_domains": ["python.org"],
            }
        ],
    )

    response = agent.run(
        "Search python.org for the latest stable Python release. "
        "Give its version, release date and a link to the release notes."
    )
    response.raise_for_status()
    print(response.content)
    for message in reversed(response.messages or []):
        if message.metrics and message.metrics.provider_metrics:
            usage = message.metrics.provider_metrics.get("server_tool_use")
            if usage:
                print("Web searches", usage.get("web_search_requests", 0))
                break
    else:
        print("Claude returned no web search metrics.")
