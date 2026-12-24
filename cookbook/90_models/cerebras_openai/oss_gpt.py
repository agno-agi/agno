"""Search the web through the OpenAI-compatible Cerebras client."""

from agno.agent.agent import Agent
from agno.models.cerebras.cerebras_openai import CerebrasOpenAI
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=CerebrasOpenAI(id="gpt-oss-120b"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
