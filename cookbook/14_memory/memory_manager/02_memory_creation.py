"""Compare storing a fact directly with extracting facts from a conversation."""

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, UserMemory
from agno.models.message import Message

if __name__ == "__main__":
    manager = MemoryManager(
        model="openai:gpt-6.1-terra", db=SqliteDb(db_url="sqlite:///:memory:")
    )
    manager.add_user_memory(
        memory=UserMemory(memory="John enjoys hiking on weekends."),
        user_id="john",
    )
    print("Direct entry", manager.get_user_memories(user_id="john"))

    manager.create_user_memories(
        messages=[
            Message(role="user", content="I play chess every Thursday."),
            Message(role="assistant", content="Do you play at a club?"),
            Message(role="user", content="Yes, at the library chess club."),
        ],
        user_id="jane",
    )
    print("Extracted facts", manager.get_user_memories(user_id="jane"))
