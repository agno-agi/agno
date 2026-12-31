"""Manage a directory with token scopes alone and leave role management off."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, UserDirectory
from agno.os.authz import ScopeAuthorizationProvider
from fastapi import FastAPI

OS_ID = environ.get("OS_ID", "authorization-demo")


def app(db: SqliteDb) -> FastAPI:
    admin = environ.get("ADMIN_SUBJECT", "admin@example.com")
    users = UserDirectory(db=db, auto_provision=True)
    users.upsert(admin, name="Bootstrap admin")
    users.upsert("bob", name="Bob", email="bob@example.com")
    users.upsert("carol", name="Carol", email="carol@example.com")

    jwks = environ.get("JWT_JWKS_FILE") or None
    key = environ.get("JWT_VERIFICATION_KEY", "").replace("\\n", "\n")
    issuer = environ.get("JWT_ISSUER") or None
    if jwks and key:
        raise ValueError("Choose either JWT_JWKS_FILE or JWT_VERIFICATION_KEY.")
    if not jwks and not key:
        raise ValueError("Set JWT_VERIFICATION_KEY or JWT_JWKS_FILE.")
    authz = Authorization(
        db=db,
        jwks_file=jwks,
        verification_keys=None if jwks else [key],
        algorithm="RS256" if jwks or "-----BEGIN " in key else "HS256",
        issuer=issuer,
        verify_audience=True,
        audience=OS_ID,
        # SQLite would otherwise enable managed roles alongside the token scopes.
        authorization_provider=ScopeAuthorizationProvider(),
        audit=True,
    )

    research = Agent(
        id="research-agent", name="Research Agent", model="openai:gpt-6.1-terra", db=db
    )
    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[research],
        cors_allowed_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
        ],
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
