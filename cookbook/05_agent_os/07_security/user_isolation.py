"""Create sessions as two people and compare their views with an administrator's."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from fastapi import FastAPI

OS_ID = "isolation-security-demo"


def app(db: SqliteDb) -> FastAPI:
    agent = Agent(
        id="isolation-agent",
        name="Isolation Agent",
        model="openai:gpt-6.1-terra",
        db=db,
    )
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
    )

    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        agents=[agent],
        user_isolation=True,
        authorization=authz,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
