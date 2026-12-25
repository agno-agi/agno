"""Give a team leader and a researcher separate model IDs."""

from agno.agent import Agent
from agno.team import Team

researcher = Agent(
    name="Researcher",
    role="Identify one finding about sleep and memory.",
    model="openai:gpt-5.4-mini",
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[researcher],
    instructions="""\
Ask the researcher for a finding.
Explain the finding to a high school student with a concrete example.
""",
)

if __name__ == "__main__":
    team.print_response("How does sleep support memory?", show_member_responses=True)
