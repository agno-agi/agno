"""Add, delete and replace sample memories in an embedded SurrealDB database."""

from _store import memory_store
from agno.memory import MemoryManager, UserMemory

if __name__ == "__main__":
    user = "jane"
    with memory_store() as db:
        manager = MemoryManager(db=db)
        name_id = manager.add_user_memory(
            memory=UserMemory(memory="Jane Doe", topics=["name"]), user_id=user
        )
        hobby_id = manager.add_user_memory(
            memory=UserMemory(memory="Enjoys tennis", topics=["hobbies"]), user_id=user
        )
        if not name_id or not hobby_id:
            raise SystemExit("Could not save the sample memories.")

        print(
            "Before:", [m.memory for m in manager.get_user_memories(user_id=user) or []]
        )
        manager.delete_user_memory(memory_id=hobby_id, user_id=user)
        manager.replace_user_memory(
            memory_id=name_id,
            memory=UserMemory(memory="Jane Mary Doe", topics=["name"]),
            user_id=user,
        )
        print(
            "After:", [m.memory for m in manager.get_user_memories(user_id=user) or []]
        )
