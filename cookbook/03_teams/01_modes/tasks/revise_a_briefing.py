"""Let the leader plan a briefing and use a critic to improve it."""

from agno.agent import Agent
from agno.team import Team, TeamMode

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Explain one capability and one limitation of a quantum computer.",
)
writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Use a concrete example for a nontechnical audience.",
)
critic = Agent(
    name="Critic",
    id="critic",
    model="openai:gpt-6.1-terra",
    role="Flag claims that confuse an experiment with a practical application.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, writer, critic],
    max_iterations=6,
    instructions="""\
Choose the tasks needed for the brief and assign them to members.
Pass completed findings to the next member in the task description.
Have Critic check the draft before you publish the revised briefing.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Prepare a two-paragraph briefing on quantum computing for a school science "
        "club.",
        stream=True,
    )
