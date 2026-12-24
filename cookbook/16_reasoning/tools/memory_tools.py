"""Recall a travel preference in a second session with memory tools."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.memory import MemoryTools
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[MemoryTools(db=db, enable_delete_memory=False), WebSearchTools()],
        instructions="""\
Save travel preferences when asked and retrieve them before planning a trip.
Search for activities using destination names only. Include links in the itinerary.
""",
    )
    user_id = "sample-traveler"
    agent.print_response(
        "Remember that I enjoy mountain hikes and want to visit Africa in December.",
        user_id=user_id,
        session_id="preferences",
        stream=True,
    )
    print("Saved preferences:", len(db.get_user_memories(user_id=user_id)))
    agent.print_response(
        "Use my saved preferences to suggest a weekend itinerary. Explain your choice.",
        user_id=user_id,
        session_id="itinerary",
        stream=True,
    )
