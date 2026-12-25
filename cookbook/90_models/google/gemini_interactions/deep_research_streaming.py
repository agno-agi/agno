"""Stream a Deep Research report with optional progress summaries."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    agent = Agent(
        model=GeminiInteractions(
            agent="deep-research-preview-04-2026", thinking_summaries="auto"
        )
    )
    prompt = (
        "Research the current state of open-source LLM inference engines."
        if args.use_async
        else "Research the history and impact of Google TPUs."
    )
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt, stream=True)
