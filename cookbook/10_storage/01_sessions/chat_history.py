"""Compare the complete chat history with just the latest exchange."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.postgres import PostgresDb

if __name__ == "__main__":
    db = PostgresDb(db_url=environ["STORAGE_POSTGRES_URL"])

    session_id = uuid4().hex
    agent = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)
    for prompt in [
        "Give me one fact about the Moon.",
        "How does that affect the oceans?",
    ]:
        response = agent.run(prompt, session_id=session_id)
        response.raise_for_status()

    history = agent.get_chat_history(session_id=session_id)
    for message in history:
        print(message.role, message.content)
    latest = agent.get_chat_history(session_id=session_id, last_n_runs=1)
    print("Messages in the last run:", len(latest))
