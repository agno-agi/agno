"""
Pause a Workflow on Elicitation in AgentOS
==========================================

Serve a workflow whose step's MCP tool asks the user questions, and answer them
through AgentOS.

With pause_on_elicitation=True, each question pauses the workflow with a step
requirement that holds the step agent's question as a user input requirement.
Continuing the run with the answered step requirement routes the answer back to
the step's agent, and the server's next question pauses the workflow again.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/91_tools/mcp/elicitation/workflow_pause_agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Trip Workflow,
and run it with "Plan me a trip to Lisbon."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from agno.workflow import Step, Workflow

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Workflow
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-workflow-pause-db", db_file="tmp/mcp_workflow_pause_agentos.db")

trip_planner = Agent(
    id="trip-planner",
    name="Trip Planner",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[
        MCPTools(
            command=f"{sys.executable} {SERVER}",
            pause_on_elicitation=True,
        )
    ],
    instructions="Plan trips with plan_trip. Do not ask the user for details in chat: the tool asks them.",
    markdown=True,
)

trip_workflow = Workflow(
    id="trip-workflow",
    name="Trip Workflow",
    steps=[Step(name="Plan", agent=trip_planner)],
    db=db,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

agent_os = AgentOS(
    id="mcp-workflow-pause-os",
    description="A workflow whose step's MCP tool pauses the workflow to ask the user.",
    workflows=[trip_workflow],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
