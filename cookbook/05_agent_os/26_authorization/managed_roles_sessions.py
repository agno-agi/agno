"""Let support read sessions and an operator delete one disposable conversation."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory
from time import time

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.session import AgentSession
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
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("support", ["sessions:read"])
    authz.define_role(
        "operator", ["sessions:read", "sessions:write", "sessions:delete"]
    )
    authz.seed(admin="alice")
    authz.assign("bob", "support")
    authz.assign("val", "operator")

    for session_id, customer in [
        ("sess-123", "customer-a"),
        ("sess-456", "customer-b"),
    ]:
        db.upsert_session(
            AgentSession(
                session_id=session_id,
                agent_id="research-agent",
                user_id=customer,
                created_at=int(time()),
            )
        )

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research],
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
