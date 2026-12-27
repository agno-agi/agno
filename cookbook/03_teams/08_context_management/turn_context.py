"""Read current project status from session state before the leader delegates."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team


def project_status(session_state: dict) -> str:
    return f"Project: Atlas. Open release blockers: {session_state['blockers']}."


writer = Agent(
    name="Writer",
    role="Draft concise project updates.",
    model="openai:gpt-6.1-terra",
)
team = Team(
    members=[writer],
    # Let Agno supply the current context on every turn.
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    instructions="""\
Give the writer the project name and blocker count when delegating.
Return the writer's update.
""",
    context=project_status,
)

if __name__ == "__main__":
    team.print_response(
        "Ask the writer for a one-sentence release update.",
        session_state={"blockers": 3},
    )
