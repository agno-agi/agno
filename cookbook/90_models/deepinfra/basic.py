"""Ask Phi-4 on DeepInfra for a mystery and choose how to read it."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.deepinfra import DeepInfra
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    display = parser.add_mutually_exclusive_group()
    display.add_argument(
        "--stream", action="store_true", help="Stream the formatted answer."
    )
    display.add_argument(
        "--events", action="store_true", help="Print the text chunks yourself."
    )
    args = parser.parse_args()
    if args.events and args.use_async:
        parser.error("Use --stream with --async. The --events example is synchronous.")

    agent = Agent(model=DeepInfra(id="microsoft/phi-4"))
    question = "Tell a two-sentence mystery set in a library."

    if args.events:
        for event in agent.run(question, stream=True):
            if isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            if isinstance(event, RunContentEvent) and event.content:
                print(event.content, end="", flush=True)
        print()
    elif args.use_async:
        asyncio.run(agent.aprint_response(question, stream=args.stream))
    else:
        agent.print_response(question, stream=args.stream)
