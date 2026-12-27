"""Combine a local clock with a time zone supplied by the application."""

from datetime import datetime, timezone

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


def get_current_date() -> str:
    """Read the current UTC date and time."""
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    print("Clock returned", now)
    return now


@tool(external_execution=True)
def get_user_timezone() -> str:
    """Read the time zone from the demo profile."""
    raise NotImplementedError("The application supplies this result.")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[get_current_date, get_user_timezone],
        instructions="""\
Call get_current_date for the UTC time and get_user_timezone for the demo profile.
Convert UTC to the profile’s time zone and include the date.
""",
    )
    run = agent.run("What time is it for the demo user?")
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_external_execution:
                print("Supplying the profile time zone")
                request.set_external_execution_result("Asia/Tokyo (UTC+09:00)")

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
