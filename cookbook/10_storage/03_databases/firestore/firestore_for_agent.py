"""Recall a travel plan across two calls and read its session from Firestore."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType

if __name__ == "__main__":
    from agno.db.firestore import FirestoreDb

    session_id = uuid4().hex
    db = FirestoreDb(
        project_id=environ["STORAGE_FIRESTORE_PROJECT"],
        session_collection="cookbook_sessions",
        runs_collection="cookbook_runs",
    )

    agent = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)

    first = agent.run(
        "I want to explore Lisbon by tram. Suggest a neighborhood.",
        session_id=session_id,
    )
    first.raise_for_status()
    print(first.content)

    reply = agent.run("What city and transport did I choose?", session_id=session_id)
    reply.raise_for_status()
    print(reply.content)

    session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if not session or not session.runs:
        raise RuntimeError("The agent session has no saved runs.")
    print("Session:", session.session_id)
    print("Saved runs:", len(session.runs))
