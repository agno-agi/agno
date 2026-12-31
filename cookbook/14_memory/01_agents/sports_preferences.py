"""Ask a memory manager to capture preferences while leaving names out."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/preference_memory.db")
    manager = MemoryManager(
        model="openai:gpt-6.1-terra",
        db=db,
        additional_instructions="""\
Capture sports preferences and update them when they change.
Refer to the person as "the user" and leave their name out of each memory.
""",
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        memory_manager=manager,
        update_memory_on_run=True,
    )

    user_id = f"athlete-{uuid4()}"
    agent.print_response(
        "I'm Sam. I enjoy swimming and soccer.", user_id=user_id, stream=True
    )
    agent.print_response("I no longer enjoy swimming.", user_id=user_id, stream=True)
    for item in manager.get_user_memories(user_id=user_id) or []:
        print(item.memory)
