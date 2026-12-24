"""Search the web with the native Cerebras client and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.cerebras import Cerebras
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Cerebras(id="gpt-oss-120b"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
