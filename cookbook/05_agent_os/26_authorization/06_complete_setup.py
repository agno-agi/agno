"""Combine a directory, managed roles, trusted token scopes and an audit trail."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, UserDirectory
from fastapi import FastAPI

OS_ID = "authorization-demo"


def app(db: SqliteDb) -> FastAPI:
    users = UserDirectory(db=db, auto_provision=True)
    users.upsert("alice", name="Alice", email="alice@example.com")
    users.upsert("bob", name="Bob", email="bob@example.com")
    users.upsert("carol", name="Carol", email="carol@example.com")

    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=True,
        audit=True,
    )
    authz.define_role("admin", ["agent_os:admin"])
    authz.define_role("viewer", ["agents:*:read"], default=True)
    authz.define_role("runner", ["agents:*:read", "agents:*:run"])
    authz.seed(admin="alice")
    authz.assign("bob", "viewer")
    authz.assign("carol", "runner")

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    vault = Agent(
        id="vault-agent", name="Vault Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research, vault],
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
