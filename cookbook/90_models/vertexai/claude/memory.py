"""Recall a user's preferences across two Claude on Vertex AI sessions.

Install sqlalchemy. The temporary SQLite database stores memories and
summaries until the script exits. These features can make extra model calls.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        agent = Agent(
            model=Claude(id="claude-sonnet-4@20250514"),
            db=db,
            user_id="sam",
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

        # The dinner session can use personal memories without the lunch transcript.
        agent.print_response(
            "What do you remember about my food preferences? Suggest a dinner.",
            session_id="dinner",
            stream=True,
        )
        for memory in agent.get_user_memories() or []:
            print(f"Saved memory: {memory.memory}")
