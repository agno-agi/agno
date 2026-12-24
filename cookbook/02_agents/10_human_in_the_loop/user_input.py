"""Let the agent decide which fields a draft still needs."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.user_control_flow import UserControlFlowTools


def draft_email(subject: str, body: str, to_address: str) -> str:
    """Preview an email without sending it."""
    return f"Draft for {to_address}\n{subject}\n{body}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[draft_email, UserControlFlowTools()],
        instructions="""\
Collect missing subject, body or to_address fields using get_user_input.
Ask for strings. Use draft_email to show the completed draft.
""",
    )
    run = agent.run("Prepare an email draft. The body is See you at noon.")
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
