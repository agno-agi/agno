"""Explain quantum computing with SiliconFlow."""

import asyncio
from argparse import ArgumentParser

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

    from agno.models.siliconflow import Siliconflow

    endpoint = (
        "https://api.siliconflow.com/v1"
        if args.region == "global"
        else "https://api.siliconflow.cn/v1"
    )
    agent = Agent(model=Siliconflow(id="openai/gpt-oss-120b", base_url=endpoint))
    prompt = "Explain quantum computing in two sentences to a high school student."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
