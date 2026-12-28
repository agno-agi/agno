"""Grant access to one agent by relationship or an explicit operator scope."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import FGAAuthorizationProvider, ScopeAuthorizationProvider
from fastapi import FastAPI

OS_ID = "authorization-demo"


class InMemoryFGA:
    def __init__(self, tuples):
        self._tuples = set(tuples)

    def check(self, user, relation, obj):
        return (user, relation, obj) in self._tuples

    def list_objects(self, user, relation, object_type):
        return [
            o
            for (u, r, o) in self._tuples
            if u == user and r == relation and o.startswith(f"{object_type}:")
        ]


def app(db: SqliteDb) -> FastAPI:
    fga = InMemoryFGA(
        {
            ("user:alice", "read", "agents:research-agent"),
            ("user:alice", "run", "agents:research-agent"),
            ("user:bob", "read", "agents:research-agent"),
        }
    )
    authz = Authorization(
        db=db,
        verification_keys=[environ["JWT_VERIFICATION_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        # Either provider can grant access. For relationships alone, pass just the FGA provider.
        authorization_provider=[
            ScopeAuthorizationProvider(),
            FGAAuthorizationProvider(fga),
        ],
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
