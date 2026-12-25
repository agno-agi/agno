"""Store a user preference and retrieve it in a different session."""

from contextlib import closing

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            memory_manager=MemoryManager(db=db, model="openai:gpt-6.1-terra"),
            enable_agentic_memory=True,
        )
        user_id = "alice"
        first = agent.run(
            "Please remember that I prefer Python over JavaScript.",
            user_id=user_id,
            session_id="profile",
        )
        first.raise_for_status()
        memories = agent.get_user_memories(user_id=user_id)
        if not memories:
            raise RuntimeError("The agent did not save the preference.")
        for memory in memories:
            print("Saved:", memory.memory)

        second = agent.run(
            "Which programming language do I prefer?",
            user_id=user_id,
            session_id="next-project",
        )
        second.raise_for_status()
        print(second.content)
