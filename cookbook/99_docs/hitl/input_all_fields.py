"""Collect every field for a workshop badge."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["name", "workshop"])
def make_badge(name: str, workshop: str) -> str:
    """Prepare a name badge for a workshop."""
    return f"Badge for {name} at {workshop}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[make_badge],
    )
    run = agent.run("Prepare a workshop badge using make_badge.")
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_user_input:
                values = {}
                for field in request.user_input_schema or []:
                    if field.value is None:
                        values[field.name] = input(
                            f"Sample value for {field.name}: "
                        ).strip()
                request.provide_user_input(values)
        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)
