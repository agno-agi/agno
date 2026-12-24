"""Ask one question using the OpenAI Responses API in sync or async mode."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print text as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async API."
    )
    options = parser.parse_args()

    agent = Agent(model=OpenAIResponses(id="gpt-6.1-terra", store=False))
    prompt = "Write a two-sentence mystery about a library book that returns itself."

    if options.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=options.stream))
    else:
        agent.print_response(prompt, stream=options.stream)
