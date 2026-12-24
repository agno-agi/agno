"""Use a LangDB model and web search to find news from France."""

from agno.agent import Agent
from agno.models.langdb import LangDB
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=LangDB(id="llama3-1-70b-instruct-v1.0"), tools=[WebSearchTools()]
    )

    agent.print_response("What is happening in France?", stream=True)
