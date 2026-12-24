"""Write one short story with Meta’s OpenAI-compatible API and choose how to receive it."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--stream", action="store_true", help="Print the reply as it arrives."
    )
    args = parser.parse_args()

    from agno.models.meta import LlamaOpenAI

    agent = Agent(model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8"))
    prompt = "Write a two-sentence horror story about a clock that stops at noon."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
