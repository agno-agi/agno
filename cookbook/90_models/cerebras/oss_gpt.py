"""Use GPT-OSS on Cerebras to search for news from France."""

from agno.agent.agent import Agent
from agno.models.cerebras.cerebras import Cerebras
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=Cerebras(id="gpt-oss-120b"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
