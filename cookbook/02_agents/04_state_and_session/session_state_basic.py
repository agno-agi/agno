"""Add groceries with a tool and inspect the stored list after the run."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext


def add_items(run_context: RunContext, items: list[str]) -> str:
    """Add the requested items to this session's shopping list."""
    if run_context.session_state is None:
        run_context.session_state = {}
    shopping_list = run_context.session_state.setdefault("shopping_list", [])
    shopping_list.extend(items)
    return ", ".join(shopping_list)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_state={"shopping_list": []},
        tools=[add_items],
        instructions="""Use add_items to update the shopping list.
The list at the start of this turn is {shopping_list}.""",
    )

    response = agent.run(
        "Add milk, eggs and bread to my shopping list.", session_id="groceries"
    )
    response.raise_for_status()
    print(response.content)
    print(
        "Stored list", agent.get_session_state(session_id="groceries")["shopping_list"]
    )
