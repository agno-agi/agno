"""
Pause a Team on Elicitation in AgentOS
======================================

Serve a team whose member's MCP tool asks the user questions, and answer them in
the AgentOS UI.

With pause_on_elicitation=True, each question pauses the member's run, and the
team lifts it to the team run as a user input requirement, stamped with the
member that asked. The AgentOS UI shows it as a form on the team's chat;
submitting the form continues the team, which routes the answer back to the
member, and the server's next question pauses the team again.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/91_tools/mcp/elicitation/team_pause_agentos.py
Try: connect http://localhost:7777 at https://os.agno.com, open Travel Team, and
ask "Plan me a trip to Lisbon."
"""

import sys
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.team import Team
from agno.tools.mcp import MCPTools

SERVER = Path(__file__).parent / "pause_server.py"

# ---------------------------------------------------------------------------
# Create Team
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-team-pause-db", db_file="tmp/mcp_team_pause_agentos.db")

trip_planner = Agent(
    id="trip-planner",
    name="Trip Planner",
    role="Plans trips with the plan_trip tool",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[
        MCPTools(
            command=f"{sys.executable} {SERVER}",
            pause_on_elicitation=True,
        )
    ],
    instructions="Plan trips with plan_trip. Do not ask the user for details in chat: the tool asks them.",
)

travel_team = Team(
    id="travel-team",
    name="Travel Team",
    members=[trip_planner],
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions="Delegate trip planning to the Trip Planner right away, without asking the user for details.",
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------

agent_os = AgentOS(
    id="mcp-team-pause-os",
    description="A team whose member's MCP tool pauses the team's run to ask the user.",
    teams=[travel_team],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
