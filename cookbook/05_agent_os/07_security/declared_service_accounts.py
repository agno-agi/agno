"""Give a deployment hook permission to run and read one private workflow."""

from contextlib import closing
from os import environ
from tempfile import TemporaryDirectory

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.os.authz import Role, ServiceAccount
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI
from pydantic import BaseModel

OS_ID = "docs"


class Release(BaseModel):
    revision: str


def sync(step_input: StepInput) -> StepOutput:
    """Echo the revision without updating any external system."""
    release = Release.model_validate(step_input.input)
    return StepOutput(content={"synced": release.revision})


def app(db: SqliteDb) -> FastAPI:
    sync_docs = Workflow(
        id="sync-docs",
        name="Sync docs",
        input_schema=Release,
        db=db,
        steps=[Step(name="Sync", executor=sync)],
    )
    role = Role(
        "docs-sync", scopes=["workflows:sync-docs:run", "workflows:sync-docs:read"]
    )
    worker = ServiceAccount(name="docs-sync-worker", role=role)
    authz = Authorization(
        verification_keys=[environ["DEMO_SIGNING_KEY"]],
        algorithm="HS256",
        verify_audience=True,
        audience=OS_ID,
        roles=[role],
        service_accounts=[worker],
    )

    agent_os = AgentOS(
        id=OS_ID,
        db=db,
        workflows=[sync_docs],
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
