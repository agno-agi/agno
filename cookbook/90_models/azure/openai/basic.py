"""Ask Azure OpenAI for a two-sentence story."""

import asyncio
from argparse import ArgumentParser
from os import environ

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.azure import AzureOpenAI

    agent = Agent(
        model=AzureOpenAI(id=environ["AZURE_OPENAI_DEPLOYMENT"]),
    )
    prompt = "Write a two-sentence mystery set in a greenhouse."

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
