"""Update a watchlist with tools and read it back from SQLite."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext


def add_to_watchlist(run_context: RunContext, ticker: str) -> str:
    """Add a symbol once, even if the user asks twice."""
    if run_context.session_state is None:
        run_context.session_state = {}
    watchlist = run_context.session_state.setdefault("watchlist", [])
    symbol = ticker.strip().upper()
    if symbol and symbol not in watchlist:
        watchlist.append(symbol)
    return str(watchlist)


def remove_from_watchlist(run_context: RunContext, ticker: str) -> str:
    """Remove a symbol if present and return the remaining symbols."""
    watchlist = (run_context.session_state or {}).get("watchlist", [])
    symbol = ticker.strip().upper()
    if symbol in watchlist:
        watchlist.remove(symbol)
    return str(watchlist)


def build_state_agent() -> Agent:
    return Agent(
        name="Agent with State Management",
        model="openai:gpt-6.1-terra",
        tools=[add_to_watchlist, remove_from_watchlist],
        db=SqliteDb(id="quickstart-state-db", db_file="tmp/quickstart/openai/state.db"),
        session_state={"watchlist": []},
        add_session_state_to_context=True,
        instructions="""Use the provided tools for every watchlist change.
Report the symbols on the list after the change.""",
    )


if __name__ == "__main__":
    agent = build_state_agent()
    session_id = "watchlist"
    if agent.get_session(session_id=session_id) is not None:
        print("Restored", agent.get_session_state(session_id=session_id)["watchlist"])

    for request in ("Add NVDA and AMD to my watchlist.", "Remove AMD."):
        result = agent.run(request, session_id=session_id)
        result.raise_for_status()
        print(request, agent.get_session_state(session_id=session_id)["watchlist"])
