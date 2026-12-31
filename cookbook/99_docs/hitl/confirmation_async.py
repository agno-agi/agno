"""Review a reservation in an async run."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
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
    run = await agent.arun(
        "Use reserve_seat to reserve one seat at the Watercolors workshop."
    )
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if (
                    await asyncio.to_thread(input, "Allow this call? [y/N] ")
                ).strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined. Do not retry.")
        run = await agent.acontinue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
