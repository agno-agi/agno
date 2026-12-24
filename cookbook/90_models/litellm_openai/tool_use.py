"""Search the web through LiteLLM's OpenAI-compatible endpoint."""

from agno.agent import Agent
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    from agno.models.litellm import LiteLLMOpenAI

    agent = Agent(model=LiteLLMOpenAI(id="gpt-5.6-luna"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
