"""Report just the new headlines when a second session sees a larger feed."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

FEED_MONDAY = [
    "acme-ships-vector-db|Acme ships a managed vector database",
    "meridian-raises-b|Meridian raises a 120M Series B for agent infra",
    "kite-os-release|Kite releases an open-source agent runtime",
]
FEED_TUESDAY = FEED_MONDAY + [
    "acme-adds-hybrid-search|Acme adds hybrid search to its vector db",
    "nimbus-gpu-cloud|Nimbus launches a spot-GPU cloud for fine-tuning",
]


if __name__ == "__main__":
    db_file = f"tmp/agent_fs_radar_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    fs = FileSystem(SqliteDb(db_file=db_file))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools(include_tools=["check_lines", "append_file"])],
        instructions="""\
You receive a date and a feed of id|headline lines.
Use check_lines with directory="seen" to find which IDs are new.
Brief only the new headlines, one bullet each. If none are new, say so.
Append the new IDs to seen/<date>.md, one per line, with unique=True.
""",
    )

    agent.print_response("2026-07-20\n" + "\n".join(FEED_MONDAY), session_id="monday")
    agent.print_response("2026-07-21\n" + "\n".join(FEED_TUESDAY), session_id="tuesday")
    for meta in fs.list("seen"):
        print(meta.path, fs.read(meta.path))
