"""
MCP Tasks in AgentOS
=============================

Serve an agent whose MCP tool runs as a task, to see the task in the AgentOS UI.

With enable_tasks=True, the server answers generate_report with a task id and
MCPTools polls it for about 20 seconds until the report is ready. The tool call
shows as running in the chat for that time.

Tasks exist only on the 2026-07-28 protocol: enable_tasks=True uses protocol_mode="auto" for you.

Prerequisites: OPENAI_API_KEY, and pip install 'agno[mcp-tasks]'
Run: python cookbook/91_tools/mcp/tasks/agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Report Agent,
and ask "Generate a report on cloud storage demand and summarize it."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-tasks-agentos-db", db_file="tmp/mcp_tasks_agentos.db")

report_agent = Agent(
    id="report-agent",
    name="Report Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[
        MCPTools(
            command=f"{sys.executable} {SERVER}",
            enable_tasks=True,
            # Only this example's tool: quarterly_report asks for input, which needs an elicitation_handler
            include_tools=["generate_report"],
            # The report takes about 20s: longer than a request, shorter than the task limit
            timeout_seconds=10,
            task_timeout_seconds=120,
        )
    ],
    instructions="Generate reports with generate_report, then summarize them.",
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

agent_os = AgentOS(
    id="mcp-tasks-agentos",
    description="An agent whose MCP tool runs as a task.",
    agents=[report_agent],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
