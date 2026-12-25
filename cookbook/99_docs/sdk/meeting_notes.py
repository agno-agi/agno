"""Look up a meeting by ID and extract action items."""

from agno.agent import Agent

NOTES = {
    "api-42": "Adopt cursor pagination. Sam will update the client by May 12.",
}


def get_meeting_notes(meeting_id: str) -> str:
    """Return the notes for a meeting by ID."""
    return NOTES.get(meeting_id, "No notes found for this meeting ID.")


meeting_notes = Agent(
    id="meeting-notes",
    name="Meeting Notes",
    model="openai:gpt-6.1-terra",
    tools=[get_meeting_notes],
    instructions="""\
Use the supplied notes or retrieve them by meeting ID.
Separate decisions from proposals. Include owners and deadlines when available.
""",
)

if __name__ == "__main__":
    result = meeting_notes.run("List the action items from meeting api-42.")
    result.raise_for_status()
    print(result.content)
