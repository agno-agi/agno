"""Serve Antigravity with SQLite session history on port 7777.

Set GEMINI_API_KEY before starting. Inspect GET /sessions after a turn.
"""

from agno.agents.antigravity import AntigravityAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

db = SqliteDb(db_file="tmp/antigravity_agentos.db")

antigravity_agent = AntigravityAgent(
    name="Antigravity",
    description="Antigravity with persisted sessions",
    db=db,
)

agent_os = AgentOS(
    name="Antigravity Sessioned",
    description="AgentOS serving an Antigravity-backed agent with SQLite sessions",
    agents=[antigravity_agent],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
