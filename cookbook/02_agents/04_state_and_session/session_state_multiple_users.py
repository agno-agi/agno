"""Keep separate lists for two shoppers and two of the same shopper's trips."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext


def add_item(run_context: RunContext, item: str) -> str:
    """Add one item to this trip's shopping list."""
    if run_context.session_state is None:
        run_context.session_state = {}
    items = run_context.session_state.setdefault("shopping_list", [])
    items.append(item)
    return ", ".join(items)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[add_item],
        session_state={"shopping_list": []},
        instructions="""Use add_item for each grocery.
This trip's list starts the turn with {shopping_list}.""",
    )

    for shopper, trip, item in [
        ("maya", "home", "milk"),
        ("leo", "home", "apples"),
        ("maya", "picnic", "grapes"),
        ("maya", "home", "bread"),
    ]:
        # Use a distinct session ID for each shopper and trip.
        session_id = f"{shopper}-{trip}"
        response = agent.run(f"Add {item}.", user_id=shopper, session_id=session_id)
        response.raise_for_status()
        print(shopper, trip, (response.session_state or {}).get("shopping_list"))
