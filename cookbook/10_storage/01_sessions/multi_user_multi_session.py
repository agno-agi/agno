"""Switch between two users and return to the first conversation."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/storage/travel.db")
    agent = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)
    lisbon = uuid4().hex
    vienna = uuid4().hex
    for user_id, session_id, message in [
        ("alex", lisbon, "I want to visit Lisbon. Suggest one neighborhood."),
        ("sam", vienna, "I want to visit Vienna. Suggest one museum."),
        ("alex", lisbon, "Which city did I choose?"),
    ]:
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(user_id, result.content)

    for user_id, session_id in [("alex", lisbon), ("sam", vienna)]:
        saved = db.get_session(
            session_id=session_id, user_id=user_id, session_type=SessionType.AGENT
        )
        if not saved or not saved.runs:
            raise RuntimeError("No runs for the selected user and session.")
        print(user_id, "saved runs:", len(saved.runs))
