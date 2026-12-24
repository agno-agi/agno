"""Find news from France using Moonshot and web search."""

from agno.agent import Agent
from agno.models.moonshot import MoonShot
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(model=MoonShot(id="kimi-k3"), tools=[WebSearchTools()])

    agent.print_response("What is happening in France?", stream=True)
