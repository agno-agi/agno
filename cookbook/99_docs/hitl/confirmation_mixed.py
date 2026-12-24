"""Look up a workshop automatically and review its reservation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


def available_workshop() -> str:
    """Look up the next workshop with open seats."""
    print("Checking available workshops")
    return "Watercolors"


@tool(requires_confirmation=True)
def reserve_seat(workshop: str) -> str:
    """Simulate a workshop reservation."""
    print("Demo reservation", workshop)
    return f"Reserved one seat for {workshop} in the demo."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[available_workshop, reserve_seat],
    )
    run = agent.run(
        "Use available_workshop, then call reserve_seat for the next open class."
    )
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if input("Allow this call? [y/N] ").strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined. Do not retry.")
        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)
