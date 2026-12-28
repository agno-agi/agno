"""Use a saved preference to shape an answer in a second session."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_2a_user_memory_always.db")
    user_id = "alice@example.com"
    learning = LearningMachine(user_memory=UserMemoryConfig(mode=LearningMode.ALWAYS))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
    )

    for session_id, message in (
        ("session_1", "I prefer concise answers with a short code example."),
        ("session_2", "How do I read a text file in Python?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        memories = learning.recall(user_id=user_id).get("user_memory")
        print(memories.get_memories_text() if memories else "No saved preferences yet.")
