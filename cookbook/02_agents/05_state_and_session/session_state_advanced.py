"""Keep a shopping list up to date across several requests."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext


def shopping_list(run_context: RunContext) -> list[str]:
    if run_context.session_state is None:
        run_context.session_state = {}
    return run_context.session_state.setdefault("shopping_list", [])


def add_item(run_context: RunContext, item: str) -> str:
    """Add a grocery once, ignoring differences in capitalization."""
    items = shopping_list(run_context)
    item = item.strip().lower()
    if not item or item in items:
        return "No change."
    items.append(item)
    return f"Added {item}."


def remove_item(run_context: RunContext, item: str) -> str:
    """Remove a grocery once it has been purchased."""
    items = shopping_list(run_context)
    item = item.strip().lower()
    if item not in items:
        return f"{item} was not on the list."
    items.remove(item)
    return f"Removed {item}."


def list_items(run_context: RunContext) -> str:
    """Read the current shopping list."""
    return ", ".join(shopping_list(run_context)) or "The list is empty."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_state={"shopping_list": []},
        tools=[add_item, remove_item, list_items],
        instructions="""Use the shopping tools to make changes and check the list.
Remove groceries I have already bought.
The list at the start of this turn is {shopping_list}.""",
    )

    for message in (
        "Add eggs and milk.",
        "I bought the eggs.",
        "Add milk and bread.",
        "What is left?",
    ):
        response = agent.run(message, session_id="groceries")
        response.raise_for_status()
        print(message, response.content)
        print(
            "Stored list",
            agent.get_session_state(session_id="groceries")["shopping_list"],
        )
