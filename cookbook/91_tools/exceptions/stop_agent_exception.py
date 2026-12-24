"""Stop the run when a shopping list needs more input from the user."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.exceptions import StopAgentRun
from agno.run import RunContext


def add_item(run_context: RunContext, item: str) -> str:
    """Save one ingredient on the shopping list."""
    if run_context.session_state is None:
        run_context.session_state = {}
    items = run_context.session_state.setdefault("shopping_list", [])
    if item not in items:
        items.append(item)
    if len(items) < 3:
        raise StopAgentRun(f"Saved {item}. Ask the shopper for more ingredients.")
    return f"Shopping list {items}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[add_item],
        db=SqliteDb(db_url="sqlite:///:memory:"),
        session_id="shopping",
        instructions="""\
Use add_item for the ingredient the shopper names.
Never invent extra ingredients.
""",
        tool_call_limit=2,
    )
    result = agent.run("Add milk to my shopping list.")
    result.raise_for_status()
    print("Run status", result.status.value)
    for call in result.tools or []:
        print(call.tool_name, call.result)
    print(
        "Saved items",
        agent.get_session_state(session_id="shopping").get("shopping_list"),
    )
