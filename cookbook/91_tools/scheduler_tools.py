"""Ask which team routines are paused using a read-only scheduling tool."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.scheduler import SchedulerTools


def review_schedules(db: SqliteDb) -> None:
    scheduler = SchedulerTools(db=db, include_tools=["list_schedules"])
    scheduler.manager.create(
        name="Friday recap",
        cron="0 16 * * 5",
        endpoint="/agents/recap/runs",
        payload={"message": "Summarize this week's releases."},
        enabled_on_create=False,
    )

    reviewer = Agent(
        model="openai:gpt-6.1-terra",
        tools=[scheduler],
        instructions="""Use list_schedules to check all routines, including paused ones.
Give the name, time and timezone of each paused routine.""",
    )
    reviewer.print_response("Which team routines are paused?")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        db = SqliteDb(db_file=str(Path(folder) / "routines.db"))
        try:
            review_schedules(db)
        finally:
            db.db_engine.dispose()
