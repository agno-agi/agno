"""Reopen a SQLite session with a fresh agent and ask about the earlier turn."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses


def ask(path: str, question: str) -> None:
    with closing(SqliteDb(db_file=path)) as db:
        agent = Agent(
            name="Garden planner",
            # Replay the messages from SQLite instead of chaining provider response IDs.
            model=OpenAIResponses(id="gpt-6.1-terra", store=False),
            db=db,
            add_history_to_context=True,
            user_id="maya",
            num_history_runs=2,
            instructions="Answer the garden question in one sentence.",
        )
        result = agent.run(question, session_id="maya-garden")
        result.raise_for_status()
        print(result.content)
        print("Saved messages:", len(agent.get_chat_history(session_id="maya-garden")))


if __name__ == "__main__":
    # Each call opens the same file. The directory is removed after both calls.
    with TemporaryDirectory() as folder:
        path = f"{folder}/garden.db"
        ask(path, "I have room for three pots of mint. Where should I put them?")
        ask(path, "Which herb did I choose and how many pots can I fit?")
