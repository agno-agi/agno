"""Find a Python release date with a bounded web search."""

import asyncio
from argparse import ArgumentParser
from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--region",
        required=True,
        choices=["global", "china"],
        help="Match the account that issued your API key.",
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the completed reply."
    )
    args = parser.parse_args()

    if not environ.get("SILICONFLOW_MODEL_ID"):
        parser.error("Set SILICONFLOW_MODEL_ID to a model that supports tool calls.")

    from agno.models.siliconflow import Siliconflow
    from agno.tools.websearch import WebSearchTools

    endpoint = (
        "https://api.siliconflow.com/v1"
        if args.region == "global"
        else "https://api.siliconflow.cn/v1"
    )
    agent = Agent(
        model=Siliconflow(id=environ["SILICONFLOW_MODEL_ID"], base_url=endpoint),
        tools=[WebSearchTools(include_tools=["web_search"], fixed_max_results=3)],
    )
    prompt = "Search python.org for the release date of Python 3.12.0. Include a link to the release page."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
