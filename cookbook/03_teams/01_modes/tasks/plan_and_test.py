"""Build a launch checklist with dependent tasks for engineering and QA."""

from agno.agent import Agent
from agno.team import Team, TeamMode

engineer = Agent(
    name="Engineer",
    id="engineer",
    model="openai:gpt-6.1-terra",
    role="Identify the minimum launch requirements for this change.",
)
tester = Agent(
    name="QA lead",
    id="tester",
    model="openai:gpt-6.1-terra",
    role="Design a test for each launch requirement.",
)

team = Team(
    name="Launch planning",
    mode=TeamMode.tasks,
    members=[engineer, tester],
    model="openai:gpt-6.1-terra",
    max_iterations=5,
    instructions="""\
Create and execute a requirements task for Engineer first.
Once it finishes, create a QA task with the requirements in its description.
Have QA lead execute it. Mark the work complete only after both results arrive.
Return a checklist of requirements with their tests and any remaining risks.
""",
    show_members_responses=True,
)


if __name__ == "__main__":
    team.print_response(
        "Plan a pilot of an undo button for sent messages. The undo window is 30 seconds.",
        stream=True,
    )
