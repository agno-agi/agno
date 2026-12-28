"""Correct a staging database address, then revert it in a temporary memory store."""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Ask OpenAI about each recalled value."
    )
    args = parser.parse_args()

    from inspeximus import Inspeximus

    if args.run:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            instructions="""\
Answer using only the remembered facts in the current request.
""",
            add_dependencies_to_context=True,
        )

    with TemporaryDirectory() as directory:
        store = Inspeximus(str(Path(directory) / "memory.json"))
        store.remember("The staging database is db-3.example", key="staging-db")
        store.remember("The staging database is db-7.example", key="staging-db")

        for stage in ("Corrected", "Reverted"):
            if stage == "Reverted":
                store.revert("staging-db")
            facts = [hit["text"] for hit in store.recall("staging database", k=3)]
            print(stage, facts)
            if args.run:
                agent.print_response(
                    "Which staging database should I use?",
                    dependencies={"memory": facts},
                    session_id=stage,
                    stream=True,
                )
