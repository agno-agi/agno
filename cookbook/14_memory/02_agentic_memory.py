"""Ask the agent to add, change and forget a hobby in a temporary profile."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    manager = MemoryManager(
        model="openai:gpt-6.1-terra",
        db=db,
        delete_memories=True,
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        memory_manager=manager,
        enable_agentic_memory=True,
    )

    for request in (
        "Please remember that my hobby is painting.",
        "What hobby do you remember?",
        "Update my hobby from painting to drawing.",
        "Forget my hobby. Delete that memory.",
    ):
        agent.print_response(request, stream=True, user_id="artist")
        memories = agent.get_user_memories(user_id="artist") or []
        print("Stored memories", [item.memory for item in memories])
