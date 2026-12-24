"""Use N1N and web search to summarize news from France."""

from agno.agent import Agent
from agno.models.n1n import N1N
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=N1N(id="gpt-5-mini"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
