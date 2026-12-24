"""Load the saved workflow by ID. Add --run to send a request to OpenAI."""

from argparse import ArgumentParser

from agno.db.sqlite import SqliteDb
from agno.workflow import get_workflow_by_id

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Send the example input to OpenAI."
    )
    args = parser.parse_args()
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    workflow = get_workflow_by_id(db=db, id="content-creation-workflow")

    if workflow is None:
        raise SystemExit("Run save_workflow.py first from the same directory.")
    print(f"Loaded {workflow.name} ({workflow.id})")
    if args.run:
        workflow.print_response(
            input="Turn this release note into a short post. Offline exports now work in airplane mode.",
            stream=True,
        )
