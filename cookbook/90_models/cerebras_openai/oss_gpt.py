"""Search the web through the Cerebras OpenAI-compatible endpoint and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.cerebras import CerebrasOpenAI
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=CerebrasOpenAI(id="gpt-oss-120b"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
