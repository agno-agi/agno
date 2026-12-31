"""Serve the Claude shipping reviewer at http://127.0.0.1:7777.

Open /config to find claude-reviewer. Ask it to read shipping.py and orders.json.
The local server has no authentication. See README.md for the curl command.
"""

import os
from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

workspace = Path(__file__).resolve().parents[1] / "data" / "sample_project"
state_dir = Path(os.getenv("HARNESS_STATE_DIR", "tmp/harnesses/claude"))

agent = ClaudeAgent(
    id="claude-reviewer",
    name="Claude Shipping Reviewer",
    db=SqliteDb(db_file=str(state_dir / "runs.db")),
    model="claude-sonnet-5-5",
    cwd=str(workspace),
    allowed_tools=["Read"],
    permission_mode="dontAsk",
    tools=["Read"],
    setting_sources=[],
    strict_mcp_config=True,
)
agent_os = AgentOS(agents=[agent])
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(
        app=app, host="127.0.0.1", port=int(os.getenv("PORT", "7777")), reload=False
    )
