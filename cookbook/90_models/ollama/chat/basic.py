"""Ask the local Ollama chat API for a two-sentence story."""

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

    agent = Agent(
        model=Ollama(id="llama3.1:8b", host="http://localhost:11434"),
    )
    prompt = "Write a two-sentence mystery set in a greenhouse."

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
