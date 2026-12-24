"""Use web search with GPT-5.6 Sol."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-5.6-sol"),
        tools=[WebSearchTools(enable_news=False)],
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
