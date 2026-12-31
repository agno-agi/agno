"""Ask an Azure OpenAI agent to search the web for recent news from France."""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.azure import AzureOpenAI
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=AzureOpenAI(id=environ["AZURE_OPENAI_DEPLOYMENT"]),
        tools=[WebSearchTools(enable_search=False, fixed_max_results=5, timelimit="w")],
    )

    agent.print_response(
        "Search for news from France this week. Summarize two reports with dates and source links.",
        stream=True,
    )
