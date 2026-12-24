"""Search the web through a LangDB project and cite dated results."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.langdb import LangDB
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=LangDB(id=environ["LANGDB_MODEL_ID"]),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
