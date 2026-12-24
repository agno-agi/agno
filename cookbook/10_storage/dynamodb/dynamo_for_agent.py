"""Recall a travel plan across two calls and read its session from DynamoDB."""

from os import environ
from uuid import uuid4

import boto3
from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.dynamo import DynamoDb

if __name__ == "__main__":
    session_id = uuid4().hex
    db = DynamoDb(
        db_client=boto3.client("dynamodb", region_name=environ["STORAGE_AWS_REGION"]),
        session_table="cookbook_sessions",
        runs_table="cookbook_runs",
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
