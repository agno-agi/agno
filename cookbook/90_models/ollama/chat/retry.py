"""Ask Ollama for a workshop title with a bounded retry policy."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "model_id", help="A model ID available to your account or server."
    )
    parser.add_argument(
        "--no-retries", action="store_true", help="Disable retries in Agno."
    )
    parser.add_argument(
        "--cloud",
        action="store_true",
        help="Send the prompt to Ollama Cloud. Charges may apply.",
    )
    args = parser.parse_args()

    if args.cloud and not getenv("OLLAMA_API_KEY"):
        raise SystemExit("Set OLLAMA_API_KEY for Ollama Cloud.")
    if not args.cloud and getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.models.ollama import Ollama

    agent = Agent(
        model=Ollama(
            id=args.model_id,
            host="https://ollama.com" if args.cloud else "http://localhost:11434",
            retries=0 if args.no_retries else 3,
            delay_between_retries=1,
            exponential_backoff=True,
        )
    )

    reply = agent.run("Suggest one short title for a watercolor workshop.")
    reply.raise_for_status()
    print(reply.content)
