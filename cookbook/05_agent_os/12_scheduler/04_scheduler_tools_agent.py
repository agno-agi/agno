"""Turn a request into a saved schedule without dispatching the scheduled job."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.scheduler import ScheduleManager
from agno.tools.scheduler import SchedulerTools


def make_planner(db: SqliteDb) -> Agent:
    scheduler = SchedulerTools(
        db=db,
        default_endpoint="/agents/daily-brief/runs",
        default_timezone="UTC",
        default_payload={"message": "Suggest one topic for today's team standup."},
        include_tools=["create_schedule"],
    )

    def schedule_brief(cron: str) -> str:
        """Set the UTC cron expression for the daily team brief."""
        return scheduler.create_schedule(name="daily-brief", cron=cron)

    return Agent(
        id="scheduler-tools-agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[schedule_brief],
        instructions="""Use schedule_brief to set the requested time in UTC.
Explain the saved schedule. This preview does not run the job.""",
    )


def serve(db: SqliteDb, planner: Agent) -> None:
    writer = Agent(id="daily-brief", model="openai:gpt-6.1-terra")
    agent_os = AgentOS(
        id="scheduler-tools-agent-os",
        db=db,
        agents=[planner, writer],
        scheduler=False,
    )
    agent_os.serve(app=agent_os.get_app(), host="127.0.0.1", port=7777)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--serve", action="store_true", help="Serve both agents locally."
    )
    modes.add_argument("--demo", action="store_true", help="Run the preview (default).")
    args = parser.parse_args()

    with TemporaryDirectory() as folder:
        db = SqliteDb(db_file=str(Path(folder) / "preview.db"))
        try:
            planner = make_planner(db)
            if args.serve:
                serve(db, planner)
            else:
                planner.print_response("Schedule a team brief every day at 09:00 UTC.")
                schedules = ScheduleManager(db).list()
                if not schedules:
                    raise RuntimeError("The agent did not save a schedule.")
                for schedule in schedules:
                    print(f"{schedule.cron} {schedule.timezone} -> {schedule.endpoint}")
        finally:
            db.db_engine.dispose()
