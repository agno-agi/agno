"""Pass a researcher's notes to a writer for a short explanation."""

from agno.agent import Agent
from agno.team import Team, TeamMode

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Explain the purpose of each training stage in a sentence.",
)
writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Turn the notes into an analogy for a first-year student.",
)

team = Team(
    mode=TeamMode.coordinate,
    model="openai:gpt-6.1-terra",
    members=[researcher, writer],
    instructions="""\
Ask the Researcher for notes on the requested stages.
Include those notes in the task you give the Writer.
Keep the analogy and explain where it breaks down.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Explain pretraining, fine-tuning and reinforcement learning from human "
        "feedback in plain English.",
        stream=True,
    )
