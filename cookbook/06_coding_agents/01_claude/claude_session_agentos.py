"""Serve a Claude chat with PostgreSQL session history on port 7777.

Start the local database with ./cookbook/scripts/run_pgvector.sh.
Send two messages with the same session ID and inspect GET /sessions.
"""

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS

db_url = "postgresql+psycopg://ai:ai@localhost:5532/ai"
pg_db = PostgresDb(db_url=db_url)

agent = ClaudeAgent(
    name="Claude Chat",
    model="claude-sonnet-5-5",
    tools=[],
    strict_mcp_config=True,
    setting_sources=[],
    db=pg_db,
)

agent_os = AgentOS(
    id="claude-session-agentos",
    name="Claude Agent SDK Example",
    description="AgentOS serving a Claude Agent SDK agent",
    agents=[agent],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
