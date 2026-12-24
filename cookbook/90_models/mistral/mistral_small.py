"""Search the web with Mistral Small and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.mistral import MistralChat
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=MistralChat(id="mistral-small-latest"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for recent Mistral Small updates. Include dates and sources.",
        stream=True,
    )
