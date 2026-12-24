"""Use the previous turn when reviewing a reservation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(requires_confirmation=True)
def reserve_seat(workshop: str) -> str:
    """Simulate a workshop reservation."""
    print("Demo reservation", workshop)
    return f"Reserved one seat for {workshop} in the demo."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[reserve_seat],
        add_history_to_context=True,
        num_history_runs=1,
        session_id="workshop",
    )
    first = agent.run(
        "Remember my workshop choice for later. It is Watercolors. Do not reserve yet."
    )
    first.raise_for_status()
    if first.is_paused:
        raise RuntimeError("The agent requested a reservation too early.")
    print(first.content)
    run = agent.run("Reserve a seat at the workshop I chose earlier with reserve_seat.")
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
