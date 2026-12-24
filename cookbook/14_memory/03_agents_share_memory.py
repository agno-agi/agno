"""Use a preference saved by one agent to guide a second agent's web search."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/shared_memory.db")
    interviewer = Agent(
        name="Interviewer",
        model="openai:gpt-6.1-terra",
        db=db,
        update_memory_on_run=True,
    )
    researcher = Agent(
        name="Researcher",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        db=db,
        add_memories_to_context=True,
    )

    user_id = f"reader-{uuid4()}"
    interviewer.print_response(
        "I follow quantum computing and prefer articles for beginners.",
        user_id=user_id,
        stream=True,
    )
    memories = researcher.get_user_memories(user_id=user_id) or []
    print("Available to the researcher", [item.memory for item in memories])
    researcher.print_response(
        "Search for a recent article on my favorite topic. Include the link and tell me why I might enjoy it.",
        user_id=user_id,
        stream=True,
    )
