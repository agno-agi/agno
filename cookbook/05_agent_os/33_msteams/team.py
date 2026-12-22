"""
Serve a Support Team on Microsoft Teams
=======================================

Route each Teams request to a technical specialist or a communications
specialist, with SQLite-backed history for later runs.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/team.py
Try in Teams: Ask "Give me a troubleshooting checklist for error E-7719 and a short customer update."
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams
from agno.team import Team

# ---------------------------------------------------------------------------
# Create the Support Team Teams AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="msteams-team-db",
    db_file="tmp/msteams_team.db",
)

technical_specialist = Agent(
    id="msteams-technical-specialist",
    name="Technical Specialist",
    role="Diagnose technical issues and suggest troubleshooting steps.",
    model=OpenAIResponses(id="gpt-5.5"),
)

communications_specialist = Agent(
    id="msteams-communications-specialist",
    name="Communications Specialist",
    role="Turn technical findings into clear customer updates.",
    model=OpenAIResponses(id="gpt-5.5"),
)

support_team = Team(
    id="msteams-support-team",
    name="Teams Support Team",
    model=OpenAIResponses(id="gpt-5.5"),
    members=[technical_specialist, communications_specialist],
    db=db,
    instructions=[
        "Delegate diagnosis to the Technical Specialist.",
        "Delegate customer-facing wording to the Communications Specialist.",
        "Return one concise response.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
)

agent_os = AgentOS(
    id="msteams-team-os",
    description="AgentOS serving a specialist support Team through Microsoft Teams.",
    teams=[support_team],
    interfaces=[MSTeams(team=support_team)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Support Team Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
