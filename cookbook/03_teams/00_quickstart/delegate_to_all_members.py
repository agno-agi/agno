"""Gather advice from two programming clubs with one delegation."""

from agno.agent import Agent
from agno.team import Team, TeamMode


def read_library_notes() -> str:
    """Read the library club’s sample notes."""
    return "Beginners finished a small game in pairs. They asked for more debugging practice."


def read_school_notes() -> str:
    """Read the school club’s sample notes."""
    return "Short daily exercises worked best. Pairs spotted mistakes more quickly."


library = Agent(
    name="Library club",
    id="library",
    role="Use read_library_notes to report what worked at the library.",
    model="openai:gpt-6.1-terra",
    tools=[read_library_notes],
)
school = Agent(
    name="School club",
    id="school",
    role="Use read_school_notes to report what worked at school.",
    model="openai:gpt-6.1-terra",
    tools=[read_school_notes],
)
team = Team(
    name="Coding clubs",
    mode=TeamMode.broadcast,
    model="openai:gpt-6.1-terra",
    members=[library, school],
    instructions="""\
Send the same question to both clubs with delegate_task_to_members.
Use their notes to recommend one exercise for a first programming session.
""",
    show_members_responses=True,
)


if __name__ == "__main__":
    team.print_response("How should we teach beginners to code?", stream=True)
