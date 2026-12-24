"""Serve a local assistant that answers questions about the sample files."""

from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.workspace import Workspace

folder = Path(__file__).parent / "sample_files"

workbench = Agent(
    name="Workbench",
    model="openai:gpt-6.1-terra",
    tools=[Workspace(root=folder, allowed=["list", "read", "search"])],
    instructions="Read the relevant files and cite their names in your answer.",
    db=SqliteDb(db_file="tmp/workbench.db"),
    enable_agentic_memory=True,
    add_history_to_context=True,
    num_history_runs=3,
)

agent_os = AgentOS(agents=[workbench], tracing=True)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app)
