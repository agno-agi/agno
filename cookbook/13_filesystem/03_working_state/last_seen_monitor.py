"""Compare two sets of latency readings using a baseline saved by the first run."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

READINGS_MONDAY = {
    "checkout-api": "210ms",
    "billing-api": "180ms",
    "search-api": "95ms",
}
READINGS_TUESDAY = {
    "checkout-api": "540ms",
    "billing-api": "185ms",
    "search-api": "96ms",
}


if __name__ == "__main__":
    db_file = f"tmp/agent_fs_monitor_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    fs = FileSystem(SqliteDb(db_file=db_file))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools()],
        instructions=f"""\
Read state/last-run.md for the previous p95 latencies.
If the file is missing, announce a baseline. Otherwise report only services
whose latency changed by more than 20 percent.
Overwrite the file with the new readings, one service per line.
{fs.instructions()}
""",
    )

    agent.print_response(f"Monday readings: {READINGS_MONDAY}", session_id="monday")
    print("Monday baseline:", fs.read("state/last-run.md"))

    agent.print_response(f"Tuesday readings: {READINGS_TUESDAY}", session_id="tuesday")
    print("Updated baseline:", fs.read("state/last-run.md"))
