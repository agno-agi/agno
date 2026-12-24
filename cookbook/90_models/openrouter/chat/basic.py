"""Write one two-sentence story with OpenRouter Chat Completions."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the complete story."
    )
    args = parser.parse_args()

    from agno.models.openrouter import OpenRouter

    agent = Agent(model=OpenRouter(id="openai/gpt-5-mini"))
    prompt = "Write a two-sentence ghost story set in a closed railway station."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.no_stream))
    else:
        agent.print_response(prompt, stream=not args.no_stream)
