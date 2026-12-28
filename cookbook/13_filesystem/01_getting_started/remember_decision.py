"""Save a database decision, then run the file again to recall it in a new process."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    fs = FileSystem(SqliteDb(db_file="tmp/filesystem/getting_started.db"))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools()],
        instructions=f"""\
Keep a record of engineering decisions.
{fs.instructions()}
""",
    )

    if fs.read("notes/decisions.md") is None:
        agent.print_response(
            "Write this decision to notes/decisions.md: use SQLite for local "
            "development and Postgres in production."
        )
        if not fs.read("notes/decisions.md"):
            raise SystemExit("No note was saved. Run the example again to retry.")
        print("Run this file again to recall the decision in a new process.")
    else:
        agent.print_response(
            "Read notes/decisions.md. Which database did we choose for local development?"
        )
