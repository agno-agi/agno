"""Choose a service tier for a single OpenAI Responses request."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=["flex", "default"], default="flex")
    parser.add_argument(
        "--model",
        default="gpt-6.1-terra",
        help="Model that supports the selected tier.",
    )
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the complete story."
    )
    args = parser.parse_args()

    agent = Agent(
        model=OpenAIResponses(id=args.model, service_tier=args.tier, store=False)
    )
    print("Requested service tier", args.tier)
    agent.print_response(
        "Write a two-sentence mystery set in a closed library.",
        stream=not args.no_stream,
    )
