"""Stream a daily news digest using xAI’s hosted search tool."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.xai import xAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--x-search", action="store_true", help="Also allow hosted search on X."
    )
    tools = [{"type": "web_search"}]
    if parser.parse_args().x_search:
        tools.append({"type": "x_search"})

    agent = Agent(
        model=xAIResponses(id="grok-4.6"),
        tools=tools,
    )
    prompt = (
        "Search the web for two international news stories from the past 24 hours. "
        "Include each publication date and cite the original reporting."
    )
    agent.print_response(prompt, stream=True)
