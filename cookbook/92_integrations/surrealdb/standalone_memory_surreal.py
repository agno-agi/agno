"""Add, delete and replace sample memories in an embedded SurrealDB database."""

if __name__ == "__main__":
    from agno.db.surrealdb import SurrealDb
    from agno.memory import MemoryManager, UserMemory
    from surrealdb import Surreal

    user = "jane"
    with Surreal("mem://") as client:
        client.use("agno", "memories")
        db = SurrealDb(
            client=client,
            db_url="mem://",
            db_creds={},
            db_ns="agno",
            db_db="memories",
        )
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
