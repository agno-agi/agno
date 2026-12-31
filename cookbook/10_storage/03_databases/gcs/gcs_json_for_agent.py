"""Recall a travel plan across two calls and read its session from Google Cloud Storage."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.gcs_json import GcsJsonDb

if __name__ == "__main__":
    session_id = uuid4().hex
    db = GcsJsonDb(
        bucket_name=environ["STORAGE_GCS_BUCKET"],
        prefix=f"cookbook/sessions/{session_id}/",
    )

    planner = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)
    first = planner.run(
        "I want to explore Lisbon by tram. Suggest a neighborhood.",
        session_id=session_id,
    )
    first.raise_for_status()
    print(first.content)

    # A new agent can recover the same conversation from the bucket.
    guide = Agent(model="openai:gpt-6.1-terra", db=db, add_history_to_context=True)
    reply = guide.run("What city and transport did I choose?", session_id=session_id)
    reply.raise_for_status()
    print(reply.content)

    session = db.get_session(session_id=session_id, session_type=SessionType.AGENT)
    if not session or not session.runs:
        raise RuntimeError("The agent session has no saved runs.")
    print("Session:", session.session_id)
    print("Saved runs:", len(session.runs))
