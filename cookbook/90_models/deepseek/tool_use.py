"""Give DeepSeek a web search function."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async-stream",
        action="store_true",
        help="Stream the search result asynchronously.",
    )
    args = parser.parse_args()

    agent = Agent(model=DeepSeek(id="deepseek-v4-flash"), tools=[WebSearchTools()])
    prompt = "Search the web for two recent news stories from France. Cite the sources."
    if args.async_stream:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt)
