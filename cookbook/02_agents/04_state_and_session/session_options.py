"""Use history to answer a question without storing a second copy in each run."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keep-copies",
        action="store_true",
        help="Save the earlier messages with each new run.",
    )
    options = parser.parse_args()
    agent = Agent(
        # Replay the messages from SQLite instead of chaining provider response IDs.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_id="book-club",
        add_history_to_context=True,
        store_history_messages=options.keep_copies,
    )
    for question in ("Our club meets on Tuesday.", "Which day does our club meet?"):
        response = agent.run(question)
        response.raise_for_status()
        print(response.content)
    agent.set_session_name(session_name="Book club schedule")
    print("Saved name:", agent.get_session_name())
    print("Chat messages:", len(agent.get_chat_history()))
    saved = agent.get_last_run_output()
    if saved:
        copied = sum(1 for message in saved.messages or [] if message.from_history)
        print("History copies in the last run:", copied)
