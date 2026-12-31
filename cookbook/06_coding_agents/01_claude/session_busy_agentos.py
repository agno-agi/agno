"""Try overlapping requests to a single Claude session on a local AgentOS."""

from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS

# Keep Agno's run state for just this server process.
db = InMemoryDb()
agent = ClaudeAgent(
    id="claude",
    name="Claude",
    model="claude-sonnet-5-5",
    cwd=str(Path(__file__).resolve().parents[1] / "data" / "sample_project"),
    db=db,
    tools=[],
    permission_mode="dontAsk",
    setting_sources=[],
    strict_mcp_config=True,
)
agent_os = AgentOS(agents=[agent], db=db, telemetry=False)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777, reload=False)
