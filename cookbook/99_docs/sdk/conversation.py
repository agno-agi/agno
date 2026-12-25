"""Ask a follow-up question using earlier messages in the same session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from meeting_notes import get_meeting_notes

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/sdk-meetings.db"),
        tools=[get_meeting_notes],
        add_history_to_context=True,
        num_history_runs=5,
    )

    session = str(uuid4())
    agent.print_response("List action items from meeting api-42.", session_id=session)
    agent.print_response("Who owns the client update?", session_id=session)
