"""Recall a user's preferences across two Ollama sessions.

Install sqlalchemy. The temporary SQLite database stores memories and
summaries until the script exits. These features can make extra model calls.
"""

from contextlib import closing
from os import getenv
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.ollama import Ollama

    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        agent = Agent(
            model=Ollama(host="http://localhost:11434", id="qwen2.5:latest"),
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
