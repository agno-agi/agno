"""Ask Cerebras for a workshop title with a bounded retry policy."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "model_id", help="A model ID available to your account or server."
    )
    parser.add_argument(
        "--no-retries", action="store_true", help="Disable retries in the Cerebras SDK."
    )
    args = parser.parse_args()

    from agno.models.cerebras import Cerebras

    agent = Agent(
        model=Cerebras(
            id=args.model_id,
            # Native SDK errors can bypass Agno's retry policy.
            max_retries=0 if args.no_retries else 3,
        )
    )

    reply = agent.run("Suggest one short title for a watercolor workshop.")
    reply.raise_for_status()
    print(reply.content)
