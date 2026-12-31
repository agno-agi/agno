"""Compute statistics in a cell and append a summary to a persistent note."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.tools.code import CodeMode

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/code_mode.db")
    notes = FileSystem(backend=db, namespace="notes")
    code = CodeMode(tools=[notes.tools()])

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[code],
        instructions=f"""\
Compute the statistics in Python.
Use the filesystem handle in the same cell to save a one-line summary.

{notes.instructions()}
""",
    )

    try:
        agent.print_response(
            "Compute the mean and population standard deviation of [12, 15, 9, 22, 30, 18, 7]. "
            "Append a line to stats/summary.md and tell me what you wrote.",
            session_id="code-mode-filesystem",
            stream=True,
        )
    finally:
        code.shutdown()
