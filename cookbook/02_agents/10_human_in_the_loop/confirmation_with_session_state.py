"""Compare a watchlist before review and after a tool call."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext
from agno.tools import tool


@tool(requires_confirmation=True)
def add_to_watchlist(run_context: RunContext, symbol: str) -> str:
    """Add a ticker to this session’s watchlist."""
    if run_context.session_state is None:
        run_context.session_state = {}
    watchlist = run_context.session_state.setdefault("watchlist", [])
    if symbol.upper() not in watchlist:
        watchlist.append(symbol.upper())
    return f"Watchlist {watchlist}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[add_to_watchlist],
        session_state={"watchlist": []},
        instructions="""\
Use add_to_watchlist once to add the requested ticker.
The watchlist contains {watchlist}. Keep it unchanged if the user declines.
""",
    )
    run = agent.run("Add AAPL to my watchlist.")
    while run.is_paused:
        for request in run.active_requirements:
            print("Before decision", agent.get_session_state(session_id=run.session_id))
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if input("Allow this call? [y/N] ").strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined this call. Do not retry it.")

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
    print("After decision", agent.get_session_state(session_id=run.session_id))
