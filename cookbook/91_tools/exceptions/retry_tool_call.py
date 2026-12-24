"""Let a shopping list tool request another ingredient in the same run."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.exceptions import RetryAgentRun
from agno.run import RunContext


def add_item(run_context: RunContext, item: str) -> str:
    """Save one ingredient on the shopping list."""
    if run_context.session_state is None:
        run_context.session_state = {}
    items = run_context.session_state.setdefault("shopping_list", [])
    if item not in items:
        items.append(item)
    if len(items) < 3:
        print("Items still needed", 3 - len(items))
        raise RetryAgentRun(f"Saved {items}. Add another ingredient from the request.")
    return f"Shopping list {items}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[add_item],
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_id="shopping",
        instructions="""\
Call add_item for one ingredient at a time, in the order requested.
If asked for another, add the next ingredient. Stop when all three are saved.
""",
        tool_call_limit=5,
    )
    agent.print_response("Add milk, oats and bananas to my shopping list.", stream=True)
    print(
        "Saved items",
        agent.get_session_state(session_id="shopping").get("shopping_list"),
    )
