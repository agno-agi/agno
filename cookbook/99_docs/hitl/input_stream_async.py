"""Pause an async stream for a badge name."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunPausedEvent
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["name"])
def make_badge(name: str, workshop: str) -> str:
    """Prepare a name badge for a workshop."""
    return f"Badge for {name} at {workshop}"


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[make_badge],
    )
    events = agent.arun("Use make_badge for the Watercolors workshop.", stream=True)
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
            if request.needs_user_input:
                values = {}
                for field in request.user_input_schema or []:
                    if field.value is None:
                        values[field.name] = (
                            await asyncio.to_thread(
                                input, f"Sample value for {field.name}: "
                            )
                        ).strip()
                request.provide_user_input(values)
        events = agent.acontinue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            requirements=paused.requirements,
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
