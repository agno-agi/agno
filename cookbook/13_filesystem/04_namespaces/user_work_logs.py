"""Keep two users’ work logs separate and see what happens without a user ID."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    db_file = f"tmp/agent_fs_tenants_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    db = SqliteDb(db_file=db_file)
    fs = FileSystem(db, namespace="assistant/{user_id}")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools()],
        instructions=f"""\
You are a project assistant. Keep your working notes in your files.
{fs.instructions()}
""",
    )

    # Each run records what the agent did for that tenant, and the namespace keeps
    # the two work logs apart.
    agent.print_response(
        "Append to work-log.md: 'Resolved a duplicate-charge refund on the checkout service.'",
        user_id="alice",
        session_id="alice-work",
    )
    agent.print_response(
        "Append to work-log.md: 'Investigated a failed invoice on the billing service.'",
        user_id="bob",
        session_id="bob-work",
    )

    print("alice asks, and gets only her own work log:")
    agent.print_response(
        "What have you logged for me so far? Check your files.",
        user_id="alice",
        session_id="alice-read",
    )

    print("anonymous run fails closed, with no shared fallback namespace:")
    agent.print_response(
        "What have you logged for me? Check your files.", session_id="anonymous"
    )

    print("proof of isolation, straight from the backend:")
    print(
        "assistant/alice ->",
        repr(fs.resolve(user_id="alice").read("work-log.md")),
    )
    print(
        "assistant/bob   ->",
        repr(fs.resolve(user_id="bob").read("work-log.md")),
    )
