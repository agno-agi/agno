"""Share a decision log between a writer and a read-only assistant."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    db_file = f"tmp/agent_fs_shared_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    db = SqliteDb(db_file=db_file)
    producer_fs = FileSystem(db, namespace="research/decisions")
    consumer_fs = FileSystem(db, namespace="research/decisions")

    recorder = Agent(
        model="openai:gpt-6.1-terra",
        tools=[producer_fs.tools()],
        instructions=f"""\
You record engineering decisions.
{producer_fs.instructions()}
""",
    )

    consumer_toolkit = consumer_fs.tools(read_only=True)
    answerer = Agent(
        model="openai:gpt-6.1-terra",
        tools=[consumer_toolkit],
        instructions=f"""\
You answer questions about past engineering decisions.
{consumer_fs.instructions(read_only=True)}
""",
    )

    print("consumer tool surface:", list(consumer_toolkit.functions.keys()))

    recorder.print_response(
        "Append these two decisions to decisions/2026-07.md, one per line: "
        "'vector db: pgvector approved for production' and "
        "'cache: redis approved for session data'."
    )

    print("the read-only consumer looks it up:")
    answerer.print_response("What was decided about the vector database? Look it up.")
