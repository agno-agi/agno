"""Use an agent's tools to edit a shopping list across workflow runs."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.workflow import Step, StepInput, StepOutput, Workflow


def add_item(run_context: RunContext, item: str) -> str:
    """Add one item to the shopping list."""
    items = run_context.session_state["items"]
    if item.lower() not in items:
        items.append(item.lower())
    return ", ".join(items)


def remove_item(run_context: RunContext, item: str) -> str:
    """Remove one item from the shopping list."""
    items = run_context.session_state["items"]
    if item.lower() in items:
        items.remove(item.lower())
    return ", ".join(items) or "Empty"


def clear_list(run_context: RunContext) -> str:
    """Clear the shopping list when explicitly requested."""
    run_context.session_state["items"].clear()
    return "Empty"


def show_list(step_input: StepInput, run_context: RunContext) -> StepOutput:
    items = run_context.session_state["items"]
    return StepOutput(content="Shopping list: " + (", ".join(items) or "Empty"))


if __name__ == "__main__":
    shopper = Agent(
        model="openai:gpt-6.1-terra",
        tools=[add_item, remove_item, clear_list],
        instructions="""\
Use the shopping list tools to make the requested change.
Clear the list only if explicitly asked to clear it.
""",
    )
    workflow = Workflow(
        name="Groceries",
        db=InMemoryDb(),
        session_state={"items": []},
        steps=[
            Step(name="Edit", agent=shopper),
            Step(name="Read back", executor=show_list),
        ],
    )

    for request in ["Add milk", "Add bread", "Remove milk", "Clear the list"]:
        print(request)
        print(workflow.run(request, session_id="weekend").content)
