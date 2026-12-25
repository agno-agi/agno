"""Run one Deep Research task through the Interactions API."""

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
        model=GeminiInteractions(
            agent="deep-research-preview-04-2026",
            thinking_summaries="auto",
            visualization="auto",
        )
    )
    prompt = (
        "Compare major open-source vector databases on indexing and query latency."
        if args.async_stream
        else "Research solid-state battery commercialization and summarize the leading approaches."
    )
    if args.async_stream:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt)
