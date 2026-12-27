"""Read the shopping list from the final event of a streamed run."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import RunContext
from agno.run.agent import RunCompletedEvent, RunErrorEvent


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

    for event in agent.run(
        "Add milk, eggs and bread to my list.",
        session_id="groceries",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunCompletedEvent):
            print("Completed run:", event.content)
            print("Session state:", event.session_state)
