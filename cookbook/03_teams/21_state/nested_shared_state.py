"""Share a shopping list between a shopping team and a meal planning team."""

from contextlib import closing
from typing import Any

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext
from agno.team import Team


def shared_state(run_context: RunContext) -> dict[str, Any]:
    if run_context.session_state is None:
        run_context.session_state = {}
    return run_context.session_state


def add_item(run_context: RunContext, item: str) -> str:
    """Add one item to the shared list."""
    items = shared_state(run_context).setdefault("shopping_list", [])
    if item.lower() not in items:
        items.append(item.lower())
    return ", ".join(items)


def remove_item(run_context: RunContext, item: str) -> str:
    """Remove an item the shopper picked up."""
    items = shared_state(run_context).setdefault("shopping_list", [])
    if item.lower() in items:
        items.remove(item.lower())
    return ", ".join(items)


def clear_list(run_context: RunContext) -> str:
    """Start a fresh shopping list."""
    shared_state(run_context)["shopping_list"] = []
    return "Shopping list cleared."


def list_items(run_context: RunContext) -> str:
    """Read the current ingredients from the shared shopping list."""
    return ", ".join(shared_state(run_context).get("shopping_list", [])) or "Empty list"


def add_chore(run_context: RunContext, chore: str) -> str:
    """Log a completed household task."""
    shared_state(run_context).setdefault("chores", []).append(chore)
    return "Logged task."


def main() -> None:
    shopper = Agent(
        name="Shopper",
        id="shopper",
        model="openai:gpt-6.1-terra",
        role="Manage the list with the shopping tools.",
        tools=[add_item, remove_item, clear_list],
    )
    chef = Agent(
        name="Chef",
        id="chef",
        model="openai:gpt-6.1-terra",
        role="Read the shared list with list_items and suggest a meal.",
        tools=[list_items],
    )
    shopping = Team(
        name="Shopping",
        id="shopping",
        members=[shopper],
        model="openai:gpt-6.1-terra",
        role="Delegate shopping list changes to Shopper.",
    )
    meals = Team(
        name="Meals",
        id="meals",
        members=[chef],
        model="openai:gpt-6.1-terra",
        role="Delegate meal suggestions to Chef.",
    )

    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        household = Team(
            model="openai:gpt-6.1-terra",
            members=[shopping, meals],
            db=db,
            session_id="household",
            session_state={"shopping_list": [], "chores": []},
            tools=[list_items, add_chore],
            instructions="""\
Send list changes to Shopping and meal requests to Meals.
Use list_items when asked to show the list.
Log each completed task with add_chore.
""",
        )
        for request in (
            "Add eggs and bread to my shopping list.",
            "What can I make with the ingredients on my list?",
            "I bought bread. Remove it from my list.",
        ):
            result = household.run(request)
            result.raise_for_status()
            print(result.content)
            state = household.get_session_state()
            print("Shopping list:", state["shopping_list"])
            print("Chores:", state["chores"])


if __name__ == "__main__":
    main()
