"""Run one SambaNova prompt in sync or async mode, with optional streaming."""

import asyncio
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--buffered", action="store_true", help="Wait for the complete reply."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.sambanova import Sambanova

    agent = Agent(model=Sambanova(id="Meta-Llama-3.3-70B-Instruct"))
    prompt = "Tell a two-sentence mystery about a missing train ticket."
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=not args.buffered))
    else:
        agent.print_response(prompt, stream=not args.buffered)
