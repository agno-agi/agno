"""Resume a Codex shipping conversation with its saved thread ID.

SQLite keeps the session in tmp/codex_sessions.db. Start a new pair of
turns each time you run this file.
"""

from os import getenv
from pathlib import Path
from uuid import uuid4

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/codex_sessions.db")

    agent = CodexAgent(
        name="Codex Chat",
        model=getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(Path(__file__).resolve().parents[1] / "data" / "sample_project"),
        approval_mode="deny_all",
        sandbox_mode="read-only",
        db=db,
    )

    session_id = f"shipping-{uuid4()}"
    agent.print_response(
        "My shop offers free shipping on orders of $100 or more. Summarize the policy.",
        stream=True,
        session_id=session_id,
    )
    agent.print_response(
        "Does an order of exactly $100 qualify?",
        stream=True,
        session_id=session_id,
    )

    print(f"Session ID: {session_id}")
