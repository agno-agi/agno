"""Compare the tools a team leader can see for sync and async runs."""

from agno.agent import Agent
from agno.team import Team
from agno.tools import Toolkit


async def search_notes(keyword: str) -> list[str]:
    """Find matching release notes."""
    notes = ["Export supports CSV.", "Export preserves the selected columns."]
    return [note for note in notes if keyword.lower() in note.lower()]


async def summarize_notes(notes: list[str]) -> str:
    """Join the matching notes into one paragraph."""
    return " ".join(notes)


researcher = Agent(
    name="Researcher",
    role="Find release notes and summarize them.",
    tools=[Toolkit(name="notes", tools=[search_notes, summarize_notes])],
)
team = Team(members=[researcher], add_member_tools_to_context=True)

if __name__ == "__main__":
    print("Member context for team.run()")
    print(team.get_members_system_message_content(async_mode=False))
    print("Member context for team.arun()")
    print(team.get_members_system_message_content(async_mode=True))
