"""Moderate a debate on remote work."""

from agno.agent import Agent
from agno.team import Team, TeamMode

proponent = Agent(
    name="Proponent",
    id="proponent",
    model="openai:gpt-6.1-terra",
    role="Defend the proposal. Give an example and address one objection.",
)
opponent = Agent(
    name="Opponent",
    id="opponent",
    model="openai:gpt-6.1-terra",
    role="Challenge the proposal. Explain a drawback and offer an alternative.",
)

team = Team(
    mode=TeamMode.broadcast,
    model="openai:gpt-6.1-terra",
    members=[proponent, opponent],
    determine_input_for_members=False,
    instructions="""\
Send the proposition to both debaters.
Identify their strongest arguments and common ground.
Name one fact that would change your verdict.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Our software team works in one time zone and hires five graduates a year. "
        "Should we become fully remote?",
        stream=True,
    )
