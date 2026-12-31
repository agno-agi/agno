"""Send one prompt directly to Ollama Cloud. Requests can incur charges."""

from argparse import ArgumentParser
from os import getenv

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-stream", action="store_true", help="Wait for the full response."
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.ollama import Ollama

    if not getenv("OLLAMA_API_KEY"):
        raise SystemExit("Set OLLAMA_API_KEY for the direct cloud API.")

    agent = Agent(model=Ollama(id="gpt-oss:120b", host="https://ollama.com"))
    agent.print_response(
        "Suggest a two-hour walking tour of Paris with three stops.",
        stream=not args.no_stream,
    )
