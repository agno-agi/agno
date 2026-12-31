"""Route a request to a single subject specialist."""

from agno.agent import Agent
from agno.team import Team, TeamMode

math = Agent(
    name="Mathematician",
    id="math",
    model="openai:gpt-6.1-terra",
    role="Solve mathematics problems and show one way to check the answer.",
)
code = Agent(
    name="Programmer",
    id="code",
    model="openai:gpt-6.1-terra",
    role="Explain an algorithm using a small example.",
)
science = Agent(
    name="Scientist",
    id="science",
    model="openai:gpt-6.1-terra",
    role="Explain a natural phenomenon using a familiar observation.",
)

team = Team(
    mode=TeamMode.route,
    model="openai:gpt-6.1-terra",
    members=[math, code, science],
    determine_input_for_members=False,
    instructions="""\
Choose one specialist based on the main topic.
Send questions about algorithms to the Programmer.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response("Why does merge sort take O(n log n) time?", stream=True)
