"""Load the saved agent by ID. Add --run to send a request to OpenAI."""

from argparse import ArgumentParser

from agno.agent import get_agent_by_id
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Send the example input to OpenAI."
    )
    args = parser.parse_args()
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    agent = get_agent_by_id(db=db, id="agno-agent")

    if agent is None:
        raise SystemExit("Run save_agent.py first from the same directory.")
    print(f"Loaded {agent.name} ({agent.id})")
    if args.run:
        agent.print_response(
            "Name three Canadian provinces and their capitals.", stream=True
        )
