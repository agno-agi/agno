"""Write a two-sentence mystery with N1N."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--buffered", action="store_true", help="Wait for the complete answer."
    )
    args = parser.parse_args()

    from agno.models.n1n import N1N

    agent = Agent(model=N1N(id="gpt-5.6-luna"))
    question = "Write a two-sentence mystery set on a deserted island."
    agent.print_response(question, stream=not args.buffered)
