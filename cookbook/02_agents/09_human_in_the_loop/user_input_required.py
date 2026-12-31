"""Ask for the recipient before preparing a draft."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["to_address"])
def draft_email(subject: str, body: str, to_address: str) -> str:
    """Preview an email without sending it."""
    return f"Draft for {to_address}\n{subject}\n{body}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[draft_email],
        instructions="Use draft_email to prepare a preview. Show the draft.",
    )
    run = agent.run(
        "Draft an email with the subject Workshop and the body See you at noon."
    )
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
