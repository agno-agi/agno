"""Have one model check the algebra before a second model explains it."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--custom",
        action="store_true",
        help="Give the reasoning agent its own instructions.",
    )
    args = parser.parse_args()

    reasoner = OpenAIResponses(
        id="gpt-6.1-terra", reasoning_effort="medium", reasoning_summary="auto"
    )
    reviewer = None
    if args.custom:
        reviewer = Agent(
            model=reasoner,
            instructions="""\
Check the algebra and state the assumptions in the proof.
Test the claim for the first three positive integers.
""",
        )

    agent = Agent(
        model="openai:gpt-4.1",
        reasoning_model=reasoner,
        reasoning_agent=reviewer,
    )
    agent.print_response(
        "Prove that the sum of the first n odd numbers equals n squared.",
        stream=True,
        show_full_reasoning=True,
    )
