"""Change a weekday schedule in memory without starting a worker or calling an agent."""

from contextlib import closing

from agno.db.sqlite import SqliteDb
from agno.scheduler import ScheduleManager

if __name__ == "__main__":
    with (
        closing(SqliteDb(db_url="sqlite:///:memory:")) as db,
        closing(ScheduleManager(db)) as manager,
    ):
        report = manager.create(
            name="weekday-report",
            user_id="editor",
            cron="0 9 * * 1-5",
            timezone="Europe/London",
            endpoint="/agents/reporter/runs",
            payload={"message": "Prepare the morning report."},
            enabled_on_create=False,
        )
        print("Original time", report.cron, report.timezone)

        manager.update(report.id, user_id="editor", cron="30 8 * * 1-5")
        saved = manager.get(report.id, user_id="editor")
        if saved is None:
            raise RuntimeError("Could not read back the schedule.")
        print("New time", saved.cron, saved.timezone)
        print("Enabled", saved.enabled)
        print("Runs", len(manager.get_runs(report.id, user_id="editor")))
