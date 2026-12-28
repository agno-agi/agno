"""Save the output of an async blog workflow in MySQL."""

import asyncio
from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.mysql import AsyncMySQLDb
from agno.workflow import Workflow
from agno.workflow.types import WorkflowExecutionInput
from pydantic import BaseModel


class ResearchTopic(BaseModel):
    topic: str
    key_points: list[str]


researcher = Agent(
    name="Researcher", model="openai:gpt-6.1-terra", output_schema=ResearchTopic
)
writer = Agent(name="Writer", model="openai:gpt-6.1-terra")


async def blog_workflow(
    workflow: Workflow, execution_input: WorkflowExecutionInput
) -> str:
    research = await researcher.arun(f"Outline this topic: {execution_input.input}")
    research.raise_for_status()
    draft = await writer.arun(
        f"Write a short post from these notes: {research.content.model_dump_json()}"
    )
    draft.raise_for_status()
    return draft.content


async def main() -> None:
    session_id = uuid4().hex
    db = AsyncMySQLDb(db_url=environ["STORAGE_ASYNC_MYSQL_URL"])
    try:
        workflow = Workflow(name="Blog generator", steps=blog_workflow, db=db)
        result = await workflow.arun(
            input="A beginner's guide to SQL indexes", session_id=session_id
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
