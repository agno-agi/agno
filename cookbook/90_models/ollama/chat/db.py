"""Use Ollama to answer a follow-up from SQLite chat history.

Install sqlalchemy. Both turns share a temporary database for this run.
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
            model=Ollama(host="http://localhost:11434", id="llama3.1:8b"),
            db=db,
            session_id="workshop",
            add_history_to_context=True,
        )

        agent.print_response(
            "Our workshop is in the Cedar room at 10 am. Give it a short title.",
            stream=True,
        )
        agent.print_response("Where and when should I meet you?", stream=True)

        session = agent.get_session()
        if session and session.runs:
            print(f"Saved turns: {len(session.runs)}")
