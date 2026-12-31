"""Load the saved team by ID. Add --run to send a request to OpenAI."""

from argparse import ArgumentParser

from agno.db.sqlite import SqliteDb
from agno.team import get_team_by_id

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Send the example input to OpenAI."
    )
    args = parser.parse_args()
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    team = get_team_by_id(db=db, id="content-team")

    if team is None:
        raise SystemExit("Run save_team.py first from the same directory.")
    print(f"Loaded {team.name} ({team.id})")
    if args.run:
        team.print_response("Write about the history of the internet.", stream=True)
