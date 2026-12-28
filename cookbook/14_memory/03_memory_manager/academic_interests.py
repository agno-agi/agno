"""Compare default and academic-only memory capture on the same text."""

from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    custom = MemoryManager(
        model="openai:gpt-6.1-terra",
        db=db,
        memory_capture_instructions="""\
Keep only the academic subjects the user wants to study.
Leave out names, hobbies and other personal details.
""",
    )
    default = MemoryManager(model="openai:gpt-6.1-terra", db=db)
    text = "I'm Jane. I play chess on weekends and want to study astronomy and physics."

    # Separate profiles keep one manager's output from influencing the other.
    custom.create_user_memories(message=text, user_id="academic")
    default.create_user_memories(message=text, user_id="default")
    print("Academic interests", custom.get_user_memories(user_id="academic"))
    print("Default capture", default.get_user_memories(user_id="default"))
