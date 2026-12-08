"""
Pause on Elicitation in AgentOS
===============================

Serve an agent whose MCP tool asks the user questions, and answer them in the
AgentOS UI.

With pause_on_elicitation=True, each question pauses the run with a user input
requirement. The AgentOS UI shows it as a form, the same as any human-in-the-loop
tool; submitting the form continues the run, and the server's next question
pauses it again.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/91_tools/mcp/elicitation/pause_agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Trip Agent, and
ask "Plan me a trip to Lisbon."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-pause-db", db_file="tmp/mcp_pause_agentos.db")

trip_agent = Agent(
    id="trip-agent",
    name="Trip Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[
        MCPTools(
            command=f"{sys.executable} {SERVER}",
            # Questions arrive as InputRequiredResult only on the 2026-07-28 protocol
            protocol_mode="auto",
            pause_on_elicitation=True,
        )
    ],
    instructions="Plan trips with plan_trip. Do not ask the user for details in chat: the tool asks them.",
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

agent_os = AgentOS(
    id="mcp-pause-os",
    description="An agent whose MCP tool pauses the run to ask the user.",
    agents=[trip_agent],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
