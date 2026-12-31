"""Ask IBM watsonx for a two-sentence story."""

import asyncio
from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    parser.add_argument(
        "--model",
        default="mistralai/mistral-small-3-1-24b-instruct-2503",
        help="Choose a model available in your watsonx project.",
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.ibm import WatsonX

    agent = Agent(
        model=WatsonX(id=args.model),
    )
    prompt = "Write a two-sentence mystery set in a greenhouse."

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
