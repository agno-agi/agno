"""Use Llama via the OpenAI-compatible client to answer a follow-up from SQLite chat history.

Install sqlalchemy. Both turns share a temporary database for this run.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    from agno.models.meta import LlamaOpenAI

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

        for question in (
            "Our workshop is in the Cedar room at 10 am. Give it a short title.",
            "Where and when should I meet you?",
        ):
            response = agent.run(question)
            response.raise_for_status()
            print(response.content)

        session = agent.get_session()
        if session and session.runs:
            print(f"Saved turns: {len(session.runs)}")
