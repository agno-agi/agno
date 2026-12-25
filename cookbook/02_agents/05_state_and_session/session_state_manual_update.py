"""Edit the shopping list in Python between two turns."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext


def add_items(run_context: RunContext, items: list[str]) -> str:
    """Add groceries to this session's list."""
    if run_context.session_state is None:
        run_context.session_state = {}
    groceries = run_context.session_state.setdefault("shopping_list", [])
    groceries.extend(items)
    return ", ".join(groceries)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_state={"shopping_list": []},
        tools=[add_items],
        instructions="""\
Use add_items when asked to add groceries.
The list at the start of this turn is {shopping_list}.
""",
    )

    first = agent.run("Add milk and eggs to my list.", session_id="groceries")
    first.raise_for_status()
    items = agent.get_session_state(session_id="groceries")["shopping_list"]
    print("Before:", items)

    agent.update_session_state(
        {"shopping_list": [*items, "chocolate"]}, session_id="groceries"
    )
    print("After:", agent.get_session_state(session_id="groceries")["shopping_list"])
    agent.print_response("What's on my list?", session_id="groceries", stream=True)
