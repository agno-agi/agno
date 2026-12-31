"""Include previously saved preferences in a new team session."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.team import Team

if __name__ == "__main__":
    assistant = Agent(
        name="Assistant",
        model="openai:gpt-6.1-terra",
        role="Suggest a small project using the supplied interests.",
    )
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/preferences.db")) as db,
    ):
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[assistant],
            db=db,
            memory_manager=MemoryManager(model="openai:gpt-6.1-terra", db=db),
            update_memory_on_run=True,
            add_memories_to_context=True,
            instructions="""\
Acknowledge new preferences.
When asked for a project, give Assistant the relevant saved interests.
""",
        )
        user_id = "jane"
        for session_id, message in (
            ("intro", "I code in Python and like weekend hikes."),
            ("project", "What small project would suit me?"),
        ):
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            memories = team.get_user_memories(user_id=user_id)
            if not memories:
                print("No memories recorded yet.")
            for memory in memories or []:
                print("Saved:", memory.memory)
