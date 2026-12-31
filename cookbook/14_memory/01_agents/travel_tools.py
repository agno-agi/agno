"""Combine explicit memory tools with web search to plan a trip."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.memory import MemoryTools
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/travel_memory.db")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[MemoryTools(db=db, enable_delete_memory=False), WebSearchTools()],
        instructions="""\
Use memory tools to save travel preferences and recall them before planning.
Use web search to verify activities. Cite the sources for your suggestions.
State any assumptions about dates or prices.
""",
    )

    user_id = f"traveler-{uuid4()}"
    agent.print_response(
        "Remember that I like hiking and local history. I'm visiting Cape Town in December.",
        stream=True,
        user_id=user_id,
        session_id=f"{user_id}-intro",
    )
    agent.print_response(
        "What would you recommend for my first day based on my saved preferences?",
        stream=True,
        user_id=user_id,
        session_id=f"{user_id}-plan",
    )
