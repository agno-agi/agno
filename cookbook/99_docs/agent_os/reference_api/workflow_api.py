"""Run an echo workflow on demand or enable the scheduler to run it later."""

from argparse import ArgumentParser
from os import getenv

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def echo(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(step_input.input))


def create_app(*, scheduler: bool = False) -> FastAPI:
    if len(getenv("OS_SECURITY_KEY", "").strip()) < 24:
        raise ValueError(
            "Set OS_SECURITY_KEY to a random token of at least 24 characters."
        )

    # Keep saved schedules separate from the on-demand example.
    workflow_id = "scheduled-echo" if scheduler else "echo"
    db = SqliteDb(db_file=f"tmp/reference-{workflow_id}.db")
    workflow = Workflow(
        id=workflow_id,
        name="Echo",
        db=db,
        steps=[Step(name="Echo", executor=echo)],
    )
    return AgentOS(
        db=db,
        workflows=[workflow],
        scheduler=scheduler,
        scheduler_base_url="http://127.0.0.1:7777",
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scheduler", action="store_true", help="Run saved schedules.")
    args = parser.parse_args()
    uvicorn.run(create_app(scheduler=args.scheduler), host="127.0.0.1", port=7777)
