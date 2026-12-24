"""Ask a model in your LangDB project for a two-sentence mystery."""

from argparse import ArgumentParser
from os import environ

from agno.agent import Agent
from agno.models.langdb import LangDB

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    agent = Agent(model=LangDB(id=environ["LANGDB_MODEL_ID"]))
    agent.print_response(
        "Tell a two-sentence mystery set in a library.", stream=args.stream
    )
