"""Inspect an audit record after async confirmation."""

import asyncio

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import AsyncSqliteDb
from agno.tools import tool


@approval(type="audit")
@tool(requires_confirmation=True)
def publish_draft(title: str) -> str:
    """Preview publication of a draft without sending it anywhere."""
    return f"Simulated publication of {title}"


async def main() -> None:
    db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
    try:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[publish_draft],
            db=db,
            instructions="""Use the publish_draft tool for the request.
Report its result or explain why it did not run.""",
        )

        run = await agent.arun("Publish the Workshop Notes draft.")
        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The model did not request the tool.")

        _previous, before = await db.get_approvals(
            run_id=run.run_id, approval_type="audit"
        )
        print("Audit records before review", before)
        for request in run.active_requirements:
            if request.needs_confirmation:
                request.confirm()

        result = await agent.acontinue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
        result.raise_for_status()
        print(result.content)
        records, _ = await db.get_approvals(run_id=run.run_id, approval_type="audit")
        for record in records:
            print("Audit decision", record["status"])
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
