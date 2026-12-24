"""Record caller-supplied user IDs on a local workflow without verifying identity."""

from contextlib import closing
from tempfile import TemporaryDirectory

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def echo(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Received {step_input.input}")


def app(db: SqliteDb) -> FastAPI:

    inbox = Workflow(
        id="inbox", name="Inbox", db=db, steps=[Step(name="Echo", executor=echo)]
    )
    agent_os = AgentOS(
        id="directory-demo",
        db=db,
        workflows=[inbox],
        user_isolation=True,
        user_directory=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/demo.db")) as db,
    ):
        uvicorn.run(app(db), host="127.0.0.1", port=7777)
