"""Choose a writer or a research and writing team from each run's state."""

from agno.agent import Agent
from agno.team import Team

writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Write a short explanation for a new programmer.",
)
researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Identify the key technical facts and one common misconception.",
)


def pick_members(session_state: dict) -> list[Agent]:
    members = [researcher, writer] if session_state.get("needs_research") else [writer]
    print("Available members", [member.name for member in members])
    return members


team = Team(
    model="openai:gpt-6.1-terra",
    members=pick_members,
    cache_callables=False,
    instructions="""\
If Researcher is available, ask for facts first and give them to Writer.
Otherwise, send the request straight to Writer.
""",
)

if __name__ == "__main__":
    team.print_response(
        "Explain a Python variable in a sentence.",
        session_state={"needs_research": False},
        stream=True,
    )
    team.print_response(
        "Explain when Python lists and tuples behave differently.",
        session_state={"needs_research": True},
        stream=True,
    )
