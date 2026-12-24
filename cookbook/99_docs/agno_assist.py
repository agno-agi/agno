"""Serve Agno Assist with documentation search, session history and tracing."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools

db = SqliteDb(db_file="tmp/agno.db")

agent = Agent(
    id="agno-assist",
    name="Agno Assist",
    model="openai:gpt-6.1-terra",
    tools=[MCPTools(url="https://mcp.agno.com")],
    instructions="""\
Search the Agno docs before answering questions about Agno.
Include a short code example when useful and link to the docs you used.
""",
    add_history_to_context=True,
    num_history_runs=3,
    db=db,
)

agent_os = AgentOS(
    db=db,
    tracing=True,
    agents=[agent],
)

app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app)
