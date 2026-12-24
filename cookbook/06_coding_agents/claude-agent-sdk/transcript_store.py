"""Resume a Claude conversation from the database in a second workspace.

Use --postgres with a dedicated database configured via TRANSCRIPT_DB_URL.
SQLite runs in a temporary folder by default. Both turns use the same
Agno session and transcript project key.
"""

import argparse
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.agents.claude.session_store import AgnoSessionStore
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus

PROJECT = "release-notes"


def open_store(folder: Path, postgres: bool) -> BaseDb:
    if postgres:
        url = os.getenv("TRANSCRIPT_DB_URL")
        if not url:
            raise SystemExit(
                "Set TRANSCRIPT_DB_URL to a dedicated PostgreSQL database."
            )
        from agno.db.postgres import PostgresDb

        return PostgresDb(db_url=url)
    return SqliteDb(db_file=str(folder / "transcripts.db"))


def make_agent(db: BaseDb, workspace: Path) -> ClaudeAgent:
    workspace.mkdir()
    return ClaudeAgent(
        id="transcript-store-demo",
        model="claude-sonnet-5-5",
        db=db,
        project_key=PROJECT,
        cwd=workspace,
        require_native_resume=True,
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
    )


def ask(agent: ClaudeAgent, session_id: str, prompt: str) -> str:
    result = agent.run(prompt, session_id=session_id)
    if result.status != RunStatus.completed:
        raise SystemExit(
            f"Turn ended with {result.status.value}. Check the SDK and transcript store."
        )
    print("Reply:", result.content)
    session = agent.get_session(session_id)
    data = (session.session_data or {}) if session else {}
    if not data.get("claude_sdk_session_id"):
        raise SystemExit("No native session ID was saved.")
    return data["claude_sdk_session_id"]


def show_transcript(db: BaseDb, native_id: str) -> int:
    entries = db.get_transcript_entries(
        framework=AgnoSessionStore.framework, project_key=PROJECT, session_id=native_id
    )
    print("Claude session:", native_id)
    print("Stored entries:", len(entries))
    # Show the entry types without dumping conversation or environment details.
    print("Latest types:", [row.get("type") for row in entries[-5:]])
    return len(entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres", action="store_true", help="Persist in PostgreSQL."
    )
    args = parser.parse_args()
    session_id = f"release-{uuid4()}"
    print("Agno session:", session_id)

    with TemporaryDirectory() as folder:
        root = Path(folder)
        with closing(open_store(root, args.postgres)) as db:
            first = make_agent(db, root / "first")
            native_id = ask(
                first,
                session_id,
                "Remember the release codename cobalt-orchard-742. Reply with OK.",
            )
            count = show_transcript(db, native_id)
            if not count:
                raise SystemExit("No stored transcript to resume. Check the database.")

        # A new instance reopens the same store with a different working directory.
        with closing(open_store(root, args.postgres)) as db:
            second = make_agent(db, root / "second")
            resumed_id = ask(second, session_id, "What was the release codename?")
            if resumed_id != native_id:
                raise SystemExit("Claude opened a different session.")
            added = show_transcript(db, resumed_id) - count
            if added <= 0:
                raise SystemExit(
                    "No new entries were saved. Check transcript persistence."
                )
            print("Entries added by the second turn:", added)
