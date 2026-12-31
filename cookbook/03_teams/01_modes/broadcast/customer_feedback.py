"""Compare three independent views of a change in customers."""

from agno.agent import Agent
from agno.team import Team, TeamMode

optimist = Agent(
    name="Optimist",
    id="optimist",
    model="openai:gpt-6.1-terra",
    role="Find one opportunity in this proposal.",
)
skeptic = Agent(
    name="Skeptic",
    id="skeptic",
    model="openai:gpt-6.1-terra",
    role="Name one downside and what would make it costly.",
)
realist = Agent(
    name="Realist",
    id="realist",
    model="openai:gpt-6.1-terra",
    role="Suggest a small test of the proposal.",
)

team = Team(
    mode=TeamMode.broadcast,
    model="openai:gpt-6.1-terra",
    members=[optimist, skeptic, realist],
    determine_input_for_members=False,
    instructions="""\
Broadcast the question to all three members.
Summarize the opportunity, the risk and one experiment to run first.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "A note-taking app has 300 individual subscribers. "
        "Two schools asked for shared accounts. Should we shift our focus to schools?",
        stream=True,
    )
