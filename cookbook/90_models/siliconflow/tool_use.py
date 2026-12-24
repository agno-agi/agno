"""Use a web search tool with SiliconFlow to find a Python release."""

from agno.agent import Agent
from agno.models.siliconflow import Siliconflow
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=Siliconflow(id="openai/gpt-oss-120b"),
        tools=[WebSearchTools()],
    )
    agent.print_response(
        "Search python.org for the release date of Python 3.12.0. "
        "Include a link to the release page.",
        stream=True,
    )
