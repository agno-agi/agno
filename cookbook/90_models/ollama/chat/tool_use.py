"""Give the local Ollama chat API a web search tool and ask for sources."""

import asyncio
from argparse import ArgumentParser
from os import getenv

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.agent import Agent
    from agno.models.ollama import Ollama
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=Ollama(id="llama3.2:latest", host="http://localhost:11434"),
        tools=[WebSearchTools()],
        instructions="""\
Search for recent reporting and cite the source of each claim.
If you cannot verify a development, leave it out.
""",
    )
    prompt = "What are two recent developments in rail travel in France?"

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
