"""Serve Codex with SQLite history and a read-only shipping workspace.

Send a follow-up with the same session ID and inspect the saved runs.
"""

from os import getenv
from pathlib import Path

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

db = SqliteDb(db_file="tmp/codex_agentos.db")

agent = CodexAgent(
    name="Codex Chat",
    model=getenv("CODEX_MODEL", "gpt-6.1-terra"),
    sandbox_mode="read-only",
    approval_mode="deny_all",
    cwd=str(Path(__file__).resolve().parents[1] / "data" / "sample_project"),
    db=db,
)

agent_os = AgentOS(
    id="codex-session-agentos",
    name="Codex Example",
    description="AgentOS serving a Codex agent with persisted sessions",
    agents=[agent],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
