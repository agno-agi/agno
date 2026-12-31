"""Search the web through N1N and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.n1n import N1N
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=N1N(id="gpt-5-mini"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
