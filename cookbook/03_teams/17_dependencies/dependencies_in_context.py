"""Fill two placeholders in team instructions with a profile and an agenda."""

from agno.agent import Agent
from agno.team import Team


def get_agenda() -> str:
    return "The design review starts at 10 am. Budget 15 minutes to prepare."


planner = Agent(
    name="Planner",
    id="planner",
    model="openai:gpt-6.1-terra",
    role="Suggest one preparation task that fits the available time.",
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[planner],
    dependencies={"profile": "Mina is a product designer.", "agenda": get_agenda},
    instructions="""\
Plan the morning for this person. {profile}
Use this schedule. {agenda}
Give the planner the relevant details and return a named reminder with a start time.
""",
)

if __name__ == "__main__":
    team.print_response("What should I do before my first meeting?", stream=True)
