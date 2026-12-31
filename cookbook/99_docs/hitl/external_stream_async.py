"""Resume an async stream with an order update."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunPausedEvent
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
    events = agent.arun(
        "Check my latest order with delivery_status. Where did it arrive and when?",
        stream=True,
    )
    while True:
        paused = None
        async for event in events:
            if isinstance(event, RunContentEvent) and event.content:
                print(event.content, end="", flush=True)
            elif isinstance(event, RunPausedEvent):
                paused = event
            elif isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
        print()
        if paused is None:
            break

        for request in paused.active_requirements:
            if request.needs_external_execution:
                print("Looking up the delivery in the sample order history")
                request.set_external_execution_result(
                    "Package 317 reached York at 09:15."
                )
        events = agent.acontinue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            requirements=paused.requirements,
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
