"""Write one two-sentence story with Qwen Plus."""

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
    parser.add_argument(
        "--thinking",
        action="store_true",
        help="Stream a response with a 5000-token thinking budget.",
    )
    args = parser.parse_args()

    if args.thinking and args.no_stream:
        parser.error("Use streaming for the thinking example.")

    from agno.models.dashscope import DashScope

    agent = Agent(
        model=DashScope(
            id="qwen-plus",
            temperature=0.5,
            enable_thinking=args.thinking,
            thinking_budget=5000 if args.thinking else None,
        )
    )
    prompt = "Write a two-sentence ghost story set in an empty train station."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
