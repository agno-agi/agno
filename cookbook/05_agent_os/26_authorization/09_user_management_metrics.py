"""Explore the directory size, signups by day and a breakdown by role."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory
from time import time

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, UserDirectory
from fastapi import FastAPI

OS_ID = "authorization-demo"


def app(db: SqliteDb) -> FastAPI:
    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=False,
    )
    authz.define_role("admin", ["agent_os:admin"], name="Administrator")
    authz.define_role("analyst", ["agents:*:read"], name="Data analyst")
    authz.define_role("viewer", ["agents:*:read"])
    authz.seed(admin="alice")
    authz.assign("bob", "analyst")
    authz.assign("carol", "analyst")
    authz.assign("dave", "viewer")

    # Keep the sample size stable as visitors query the API.
    users = UserDirectory(db=db, auto_provision=False)
    for person in ("alice", "bob", "carol", "dave", "erin", "frank"):
        users.upsert(person, name=person.title(), email=f"{person}@example.com")
    users.set_disabled("frank", True)

    now = int(time())
    for person, days_ago in [("bob", 3), ("carol", 3), ("dave", 1)]:
        row = users.get(person)
        if row:
            row.pop("id", None)
            row["created_at"] = now - days_ago * 86400
            db.upsert_authz_user(person, row)

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research],
        authorization=authz,
        user_directory=users,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
