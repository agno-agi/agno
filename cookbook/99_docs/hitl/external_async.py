"""Provide an order update during an async pause."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(external_execution=True)
def delivery_status() -> str:
    """Check the status of the most recent order."""
    raise NotImplementedError("The application supplies the status.")


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[delivery_status],
    )
    run = await agent.arun(
        "Check my latest order with delivery_status. Where did it arrive and when?"
    )
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_external_execution:
                print("Looking up the delivery in the sample order history")
                request.set_external_execution_result(
                    "Package 317 reached York at 09:15."
                )
        run = await agent.acontinue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
