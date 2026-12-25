"""See which preference the agent saved before starting a second session."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager

if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/memory.db")) as db,
    ):
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            memory_manager=MemoryManager(db=db, model="openai:gpt-6.1-terra"),
            enable_agentic_memory=True,
            add_memories_to_context=True,
        )
        agent.print_response(
            "Remember that I use Python for code examples.",
            user_id="user-42",
            session_id="session-1",
        )
        memories = agent.get_user_memories(user_id="user-42") or []
        print("Saved memories", [item.memory for item in memories])
        agent.print_response(
            "Which language do I prefer for examples?",
            user_id="user-42",
            session_id="session-2",
        )
