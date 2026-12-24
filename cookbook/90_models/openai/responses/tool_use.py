"""Ask an OpenAI Responses agent to find a recent news story with DDGS."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print text as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async API."
    )
    options = parser.parse_args()

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        tools=[WebSearchTools(enable_search=False)],
        instructions="""\
Use search_news to find a recent story about the topic.
Give the headline, publication date and link, or say if no relevant story was found.
""",
    )
    prompt = "What is happening with train travel in France?"

    if options.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=options.stream))
    else:
        agent.print_response(prompt, stream=options.stream)
