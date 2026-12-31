"""Search for one recent AI announcement with Qwen Plus."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the completed reply."
    )
    args = parser.parse_args()

    from agno.models.dashscope import DashScope
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=DashScope(id="qwen-plus"),
        tools=[WebSearchTools(include_tools=["web_search"], fixed_max_results=3)],
        add_datetime_to_context=True,
    )
    prompt = "Find a recent AI model release. Give its date and link to the original announcement."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
