"""Set a high thinking level for a Gemini interaction."""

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

    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash", thinking_level="high")
    )
    prompt = (
        "Why do the interior angles of a Euclidean triangle sum to 180 degrees?"
        if args.async_stream
        else "A train travels at 60 mph for 2.5 hours, then at 80 mph for 1.5 hours. "
        "What are the total distance and average speed?"
    )
    if args.async_stream:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt)
