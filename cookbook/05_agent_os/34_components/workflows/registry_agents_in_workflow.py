"""Expose stable agent IDs for workflow steps at http://localhost:7777/registry?resource_type=agent."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS

db = SqliteDb(
    db_file="tmp/registry_agents_in_workflow.db", id="registry_agents_in_workflow-db"
)

# Keep these IDs stable so saved workflow steps can still resolve their agents.
research_agent = Agent(
    id="research-agent",
    name="Research Agent",
    model="openai:gpt-6.1-terra",
    role="Research topics and extract key insights",
)

writer_agent = Agent(
    id="writer-agent",
    name="Writer Agent",
    model="openai:gpt-6.1-terra",
    role="Write content based on research",
)

# AgentOS discovers both agents without saving copies to the database.
agent_os = AgentOS(
    description="Code-defined agents for workflow steps",
    db=db,
    agents=[research_agent, writer_agent],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app)
