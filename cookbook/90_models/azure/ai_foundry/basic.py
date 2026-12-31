"""Use an existing classic Azure AI Foundry deployment for a short story."""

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
    from agno.models.azure import AzureAIFoundry

    model = AzureAIFoundry(id=environ["AZURE_FOUNDRY_DEPLOYMENT"])
    agent = Agent(
        model=model,
    )
    prompt = "Write a two-sentence mystery set in a greenhouse."

    async def run_async() -> None:
        try:
            await agent.aprint_response(prompt, stream=args.stream)
        finally:
            await model.aclose()

    if args.use_async:
        asyncio.run(run_async())
    else:
        try:
            agent.print_response(prompt, stream=args.stream)
        finally:
            model.close()
