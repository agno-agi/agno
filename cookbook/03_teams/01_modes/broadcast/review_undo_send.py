"""Collect three independent reviews of the same product decision."""

from agno.agent import Agent
from agno.team import Team, TeamMode

product = Agent(
    name="Product manager",
    id="product",
    model="openai:gpt-6.1-terra",
    role="Explain which customers would benefit and how to measure success.",
)
engineer = Agent(
    name="Engineer",
    id="engineer",
    model="openai:gpt-6.1-terra",
    role="Identify one technical risk and propose a mitigation.",
)
designer = Agent(
    name="Designer",
    id="designer",
    model="openai:gpt-6.1-terra",
    role="Check usability and accessibility for new customers.",
)

team = Team(
    name="Product review",
    members=[product, engineer, designer],
    mode=TeamMode.broadcast,
    determine_input_for_members=False,
    model="openai:gpt-6.1-terra",
    instructions="""\
Use delegate_task_to_members to collect three independent reviews.
Recommend a decision, then list the questions the pilot must answer.
""",
    show_members_responses=True,
)


if __name__ == "__main__":
    team.print_response(
        "Should we let customers undo a sent message for 30 seconds? We can pilot with 50 accounts.",
        stream=True,
    )
