"""Allow the model to add and update memories while keeping deletion disabled."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    manager = MemoryManager(
        model="openai:gpt-6.1-terra",
        db=db,
        add_memories=True,
        update_memories=True,
        delete_memories=False,
        clear_memories=False,
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        memory_manager=manager,
        enable_agentic_memory=True,
        db=db,
    )

    for request in (
        "Remember that I take photos on weekends.",
        "Update my weekend hobby to rock climbing. I no longer take photos.",
    ):
        agent.print_response(request, stream=True, user_id="climber")
        memories = manager.get_user_memories(user_id="climber") or []
        print("Saved hobbies", [item.memory for item in memories])
