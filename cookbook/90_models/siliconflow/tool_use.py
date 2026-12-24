"""Use a web search tool with SiliconFlow to find a Python release."""

from os import environ

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.siliconflow import Siliconflow
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Siliconflow(
            id=environ["SILICONFLOW_MODEL_ID"],
            base_url="https://api.siliconflow.com/v1",
        ),
        tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
    )
    agent.print_response(
        "Search python.org for the release date of Python 3.12.0. "
        "Include a link to the release page.",
        stream=True,
    )
