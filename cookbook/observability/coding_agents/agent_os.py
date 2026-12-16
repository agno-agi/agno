"""
Serve coding agents with tracing
================================

Run with `uvicorn agent_os:app`.
Open Traces in the control plane after asking either agent to review a file.
"""

from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

db = SqliteDb(db_file="tmp/coding-agents.db")
workspace = str(Path(__file__).parent)

codex = CodexAgent(
    id="codex",
    name="Codex",
    db=db,
    cwd=workspace,
    sandbox_mode="read-only",
    approval_mode="deny_all",
)
claude = ClaudeAgent(
    id="claude",
    name="Claude Code",
    db=db,
    cwd=workspace,
    tools=["Read"],
    allowed_tools=["Read"],
    permission_mode="dontAsk",
)

agent_os = AgentOS(agents=[codex, claude], db=db, tracing=True)
app = agent_os.get_app()
