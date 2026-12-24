"""Run a slow Investigator workflow and keep chatting while it works."""

import asyncio
from os import getenv

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI

SECONDS = 20


async def investigate(step_input: StepInput) -> StepOutput:
    await asyncio.sleep(SECONDS)
    return StepOutput(
        content="The nightly export fails because the job still uses the old IAM role."
    )


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/super_agent_background.db")
    investigator = Workflow(
        id="investigator",
        name="Investigator",
        description="Investigates an incident. Takes a while.",
        db=db,
        steps=[Step(name="investigate", executor=investigate)],
    )
    agent_os = AgentOS(
        name="Background runs demo",
        db=db,
        workflows=[investigator],
        manager=OSManager(
            model=OpenAIResponses(id="gpt-6.1-terra"),
            access_docs=False,
            # Each automatic report is another model run.
            report_finished_work=getenv("REPORT_FINISHED_WORK") == "1",
        ),
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
