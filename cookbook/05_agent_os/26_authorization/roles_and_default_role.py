"""Provision new users as members and promote one to a platform role."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization, UserDirectory
from agno.os.authz import PLATFORM, READ, RUN, Role
from fastapi import FastAPI

OS_ID = "authorization-demo"


def app(db: SqliteDb) -> FastAPI:
    member = Role("member", scopes=[*READ, *RUN], name="Member")
    platform = Role("platform", scopes=[*READ, *RUN, *PLATFORM], name="Platform")
    users = UserDirectory(default_role=member)

    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        trust_token_scopes=True,
        roles=[member, platform],
    )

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
