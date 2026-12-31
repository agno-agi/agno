"""Ask Gemini for a story through the Interactions API."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    agent = Agent(model=GeminiInteractions(id="gemini-3.7-flash"))
    prompt = "Write a two-sentence horror story set in a library."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
