"""Ask Mistral Small to search for recent news about its model family."""

from agno.agent import Agent
from agno.models.mistral import MistralChat
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=MistralChat(id="mistral-small-latest"), tools=[WebSearchTools()]
    )

    agent.print_response("What is the latest news about Mistral Small?", stream=True)
