"""Resume a simulated migration from a checkpoint in a fresh conversation."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    db_file = f"tmp/agent_fs_checkpoint_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    fs = FileSystem(SqliteDb(db_file=db_file))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools()],
        instructions=f"""\
Simulate a data migration. No real data should move.
1. Export the users table.
2. Export the orders table.
3. Verify the row counts.
4. Write the summary report.
Read state/checkpoint.md first. A missing file means no steps are complete.
Describe the next two steps and overwrite the file with all completed steps.
{fs.instructions()}
""",
    )

    # Distinct session_ids, so session 2 shares no conversation state with
    # session 1 and can only resume from the checkpoint file.
    print("session 1: no checkpoint exists yet")
    agent.print_response("Continue the migration.", session_id="migration-1")
    print("checkpoint after session 1:")
    print(fs.read("state/checkpoint.md"))

    print("session 2: a fresh session resumes from the checkpoint")
    agent.print_response("Continue the migration.", session_id="migration-2")
    print("checkpoint after session 2:")
    print(fs.read("state/checkpoint.md"))
