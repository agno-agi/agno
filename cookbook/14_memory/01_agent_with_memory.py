"""Remember a weekend hobby across sessions, then inspect a correction."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=SqliteDb(db_file="tmp/weekend_memory.db"),
    update_memory_on_run=True,
)

if __name__ == "__main__":
    # Start a separate profile on each run without clearing anyone's memories.
    user_id = f"weekend-{uuid4()}"
    print(f"Profile {user_id}")
    agent.print_response(
        "I go hiking in the mountains every Saturday.",
        user_id=user_id,
        session_id=f"{user_id}-first",
        stream=True,
    )
    agent.print_response(
        "Which activity do I usually do on Saturdays?",
        user_id=user_id,
        session_id=f"{user_id}-second",
        stream=True,
    )
    print("Before the correction", agent.get_user_memories(user_id=user_id))
    agent.print_response(
        "I stopped hiking. I play soccer on Saturdays now.",
        user_id=user_id,
        session_id=f"{user_id}-second",
        stream=True,
    )
    print("After the correction", agent.get_user_memories(user_id=user_id))
