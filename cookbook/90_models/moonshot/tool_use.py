"""Search the web with Kimi K3 and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.moonshot import MoonShot
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=MoonShot(id="kimi-k3", reasoning_effort="low"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
