"""
Run agents as MCP tasks
=======================

With MCPConfig(enable_tasks=True), a 2026-07-28 MCP client can run an agent as
a task: run_agent returns a task id at once, and the client polls tasks/get
for the result or calls tasks/cancel to stop the run. Nobody holds a call open
while the agent works.

The run is a background run, so it needs a database. With a durable queue
(QueueConfig(durable=True)) it runs on whichever worker claims it; otherwise on
the worker that accepted it. Any worker that shares the database can report on it.

When the run pauses, here for a confirmation, the task asks through tasks/get
and the client answers with tasks/update.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/05_agent_os/14_mcp/tasks.py
Try: in another terminal, run tasks_client.py
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.config import MCPConfig
from agno.tools import tool

# ---------------------------------------------------------------------------
# Create an MCP-enabled AgentOS that serves tasks
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-tasks-db", db_file="tmp/mcp_tasks.db")


@tool(requires_confirmation=True)
def publish_report(title: str, summary: str) -> str:
    """Publish a report. The caller confirms before it is published."""
    return f"Published '{title}'"


report_agent = Agent(
    id="report-agent",
    name="Report Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[publish_report],
    instructions=(
        "Write a three-sentence report on the topic you are given and publish it with publish_report. "
        "Do not ask for confirmation in chat: the tool asks the user. "
        "Then reply with the report and whether it was published."
    ),
)

agent_os = AgentOS(
    id="mcp-tasks-os",
    description="AgentOS that runs agents as MCP tasks.",
    db=db,
    agents=[report_agent],
    mcp=MCPConfig(default_tools=True, enable_tasks=True),
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
