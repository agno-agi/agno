"""Set a 30-second request timeout on the Google Gen AI client."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    agent = Agent(model=Gemini(id="gemini-3.7-flash", timeout=30.0))
    prompt = "Write a two-sentence horror story."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt))
    else:
        agent.print_response(prompt)
