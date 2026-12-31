"""Recall a user's preferences across two Perplexity sessions.

Set PERPLEXITY_API_KEY for chat and OPENAI_API_KEY for memory extraction.
Install sqlalchemy. The temporary SQLite database stores memories and
summaries until the script exits. These features can make extra model calls.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.memory import MemoryManager
    from agno.models.perplexity import Perplexity

    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        agent = Agent(
            model=Perplexity(id="sonar-pro"),
            db=db,
            user_id="sam",
            # Sonar answers the user. A tool-capable model writes the memories.
            memory_manager=MemoryManager(model="openai:gpt-6.1-terra", db=db),
            update_memory_on_run=True,
            enable_session_summaries=True,
        )

        agent.print_response(
            "I prefer vegetarian lunches and avoid mushrooms. Suggest one sandwich.",
            session_id="lunch",
            stream=True,
        )
        summary = agent.get_session_summary(session_id="lunch")
        if summary:
            print(f"Lunch summary: {summary.summary}")

        memories = agent.get_user_memories()
        if not memories:
            print(
                "No preferences were saved. Check that the model can call memory tools."
            )
        for memory in memories or []:
            print(f"Saved memory: {memory.memory}")

        # The dinner session can use personal memories without the lunch transcript.
        agent.print_response(
            "What do you remember about my food preferences? Suggest a dinner.",
            session_id="dinner",
            stream=True,
        )
