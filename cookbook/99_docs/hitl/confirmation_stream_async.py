"""Pause an async stream to review a reservation."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunPausedEvent
from agno.tools import tool


@tool(requires_confirmation=True)
def reserve_seat(workshop: str) -> str:
    """Simulate a workshop reservation."""
    print("Demo reservation", workshop)
    return f"Reserved one seat for {workshop} in the demo."


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[reserve_seat],
    )
    events = agent.arun(
        "Use reserve_seat to reserve one seat at the Watercolors workshop.", stream=True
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
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if (
                    await asyncio.to_thread(input, "Allow this call? [y/N] ")
                ).strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined. Do not retry.")
        events = agent.acontinue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            requirements=paused.requirements,
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
