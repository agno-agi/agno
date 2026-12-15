"""Have a planner and a writer work together on a workshop invitation."""

from agno.agent import Agent
from agno.team import Team

planner = Agent(
    name="Planner",
    role="Plan a hands-on workshop with a time budget for each activity.",
    model="openai:gpt-6.1-terra",
)

writer = Agent(
    name="Writer",
    role="Turn a workshop agenda into a short invitation for attendees.",
    model="openai:gpt-6.1-terra",
)

team = Team(
    name="Workshop Team",
    model="openai:gpt-6.1-terra",
    members=[planner, writer],
    instructions="""\
Ask the planner for an agenda, then give that agenda to the writer.
Return the writer's invitation with the timed agenda.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Invite new contributors to a 45-minute workshop on their first pull request.",
        stream=True,
    )
