"""Use Synthorai and web search to find recent news from France."""

from agno.agent import Agent
from agno.models.synthorai import Synthorai
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=Synthorai(id="claude-opus-5"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
