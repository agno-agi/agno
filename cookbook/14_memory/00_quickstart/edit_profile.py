"""Add, replace and remove only this script's sample memories without a model."""

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager, UserMemory

if __name__ == "__main__":
    manager = MemoryManager(db=SqliteDb(db_url="sqlite:///:memory:"))
    user_id = "jane"
    name_id = manager.add_user_memory(
        memory=UserMemory(memory="The user's name is Jane Doe.", topics=["name"]),
        user_id=user_id,
    )
    hobby_id = manager.add_user_memory(
        memory=UserMemory(memory="Jane enjoys tennis.", topics=["hobbies"]),
        user_id=user_id,
    )
    if not name_id or not hobby_id:
        raise RuntimeError("Could not store both sample memories.")
    for item in manager.get_user_memories(user_id=user_id) or []:
        print("Before", item.memory)

    manager.replace_user_memory(
        memory_id=name_id,
        memory=UserMemory(memory="The user's name is Jane Mary Doe.", topics=["name"]),
        user_id=user_id,
    )
    manager.delete_user_memory(user_id=user_id, memory_id=hobby_id)
    for item in manager.get_user_memories(user_id=user_id) or []:
        print("After", item.memory)
