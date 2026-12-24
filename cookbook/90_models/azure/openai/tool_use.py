"""Ask an Azure OpenAI agent to search the web for recent news from France."""

from agno.agent import Agent
from agno.models.azure import AzureOpenAI
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=AzureOpenAI(id="gpt-5.6-luna"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
