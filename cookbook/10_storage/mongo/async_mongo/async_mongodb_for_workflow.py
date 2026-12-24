"""Run a two-step content planner and read the workflow session from MongoDB."""

import asyncio
from os import environ
from uuid import uuid4

from agno.db.base import SessionType
from agno.db.mongo import AsyncMongoDb
from agno.workflow import Workflow
from agno.workflow.types import StepInput, StepOutput


def outline(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"{step_input.input}: introduction, walkthrough, recap")


def schedule(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Monday newsletter — {step_input.previous_step_content}")


async def main() -> None:
    session_id = uuid4().hex
    db = AsyncMongoDb(db_url=environ["STORAGE_MONGO_URL"], db_name="cookbook_storage")
    try:
        workflow = Workflow(name="Content planner", db=db, steps=[outline, schedule])
        result = await workflow.arun(
            input="Getting started with SQL", session_id=session_id
        )
        result.raise_for_status()
        print(result.content)

        session = await db.get_session(
            session_id=session_id, session_type=SessionType.WORKFLOW
        )
        if not session or not session.runs:
            raise RuntimeError("The workflow session has no saved runs.")
        print("Session:", session.session_id)
        print("Saved runs:", len(session.runs))
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
