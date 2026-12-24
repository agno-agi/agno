"""Use Llama via the OpenAI-compatible client to answer a follow-up from SQLite chat history.

Install sqlalchemy. Both turns share a temporary database for this run.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.meta import LlamaOpenAI

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(
            SqliteDb(
                db_file=f"{directory}/chat.db", session_table="llama_openai_sessions"
            )
        ) as db,
    ):
        agent = Agent(
            model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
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
