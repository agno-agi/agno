"""
Team Context
============

Give the team leader the latest project status. Try changing the number
of open issues in the session state.
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team


# ---------------------------------------------------------------------------
# Read the current project status
# ---------------------------------------------------------------------------
def project_status(session_state: dict) -> str:
    return f"Project: Atlas. Open release blockers: {session_state['blockers']}."


# ---------------------------------------------------------------------------
# Create the Team
# ---------------------------------------------------------------------------
writer = Agent(
    name="Writer",
    role="Draft concise project updates.",
    model=OpenAIResponses(id="gpt-5.6-luna", store=False),
)
team = Team(
    members=[writer],
    model=OpenAIResponses(id="gpt-5.6-luna", store=False),
    instructions="Give the writer the project name and blocker count when delegating.",
    context=project_status,
)

# ---------------------------------------------------------------------------
# Run the Team
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    team.print_response(
        "Ask the writer for a one-sentence release update.",
        session_state={"blockers": 3},
    )
