"""Serve the Codex shipping reviewer at http://127.0.0.1:7777.

Open /config to find codex-reviewer. Ask it to read shipping.py and orders.json.
The local server has no authentication. See README.md for the curl command.
"""

import os
from pathlib import Path

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

workspace = Path(__file__).resolve().parents[1] / "data" / "sample_project"
state_dir = Path(os.getenv("HARNESS_STATE_DIR", "tmp/harnesses/codex"))

agent = CodexAgent(
    id="codex-reviewer",
    name="Codex Shipping Reviewer",
    db=SqliteDb(db_file=str(state_dir / "runs.db")),
    model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
    cwd=str(workspace),
    sandbox_mode="read-only",
    approval_mode="deny_all",
    reasoning_effort="low",
)
agent_os = AgentOS(agents=[agent])
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(
        app=app, host="127.0.0.1", port=int(os.getenv("PORT", "7777")), reload=False
    )
