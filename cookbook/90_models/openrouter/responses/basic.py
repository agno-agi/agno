"""Use OpenRouter Responses with reasoning enabled. Pass --async to try the async call."""

import argparse
import asyncio

from agno.agent import Agent

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    from agno.models.openrouter import OpenRouterResponses

    agent = Agent(
        model=OpenRouterResponses(id="openai/gpt-oss-20b", reasoning={"enabled": True}),
    )
    question = "A meeting lasts 45 minutes and ends at 14:20. When did it start?"
    if args.use_async:
        asyncio.run(agent.aprint_response(question))
    else:
        agent.print_response(question)
