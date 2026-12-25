"""Use Google Search directly in a Gemini interaction."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async-stream",
        action="store_true",
        help="Stream an alternative question with the async client.",
    )
    args = parser.parse_args()

    agent = Agent(model=GeminiInteractions(id="gemini-3.7-flash", search=True))
    prompt = (
        "What are today's top news stories? Include links."
        if args.async_stream
        else "What are the latest developments in quantum computing? Include links."
    )
    if args.async_stream:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt)
