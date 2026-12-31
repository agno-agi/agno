"""Collect topics for a newsletter across separate runs using SQLite."""

from argparse import ArgumentParser
from contextlib import closing

from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.run import RunContext
from agno.workflow import StepInput, StepOutput, Workflow


def add_topic(step_input: StepInput, run_context: RunContext) -> StepOutput:
    topics = run_context.session_state.setdefault("topics", [])
    if step_input.input not in topics:
        topics.append(step_input.input)
    return StepOutput(content="\n".join(f"- {topic}" for topic in topics))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("topic", nargs="?", default="Sunday hours at the library")
    parser.add_argument("--issue", default="monday", help="Choose a newsletter issue.")
    args = parser.parse_args()

    with closing(SqliteDb(db_file="tmp/storage/newsletter.db")) as db:
        newsletter = Workflow(name="Newsletter", db=db, steps=[add_topic])
        result = newsletter.run(input=args.topic, session_id=args.issue)
        result.raise_for_status()
        print(result.content)

        saved = db.get_session(session_id=args.issue, session_type=SessionType.WORKFLOW)
        if not saved or not saved.runs:
            raise RuntimeError("The newsletter was not saved.")
        print("Issue:", saved.session_id)
        print("Saved runs:", len(saved.runs))
