"""Triage two overlapping ticket batches using a log of previously seen IDs."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    db_file = f"tmp/agent_fs_records_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    fs = FileSystem(SqliteDb(db_file=db_file))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools(include_tools=["check_lines", "append_file"])],
        instructions="""\
Triage support tickets by listing their IDs.
Check the IDs with check_lines in the seen directory before each batch.
List new and skipped IDs separately. Append only new IDs to seen/2026-07-24.md,
one per line, with unique=True.
""",
    )

    print("pass 1: fresh store, both tickets are new")
    agent.print_response("Triage TICKET-101 and TICKET-102.")

    print("pass 2: overlapping batch, only TICKET-103 is new")
    agent.print_response("Triage TICKET-101, TICKET-102 and TICKET-103.")

    print("the record log now contains:")
    print(fs.read("seen/2026-07-24.md"))
