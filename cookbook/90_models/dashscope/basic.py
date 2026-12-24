"""Write one two-sentence story with Qwen Plus and choose how to receive it."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.dashscope import DashScope

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the complete story."
    )
    args = parser.parse_args()

    agent = Agent(model=DashScope(id="qwen-plus", temperature=0.5))
    prompt = "Write a two-sentence ghost story set in an empty train station."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
