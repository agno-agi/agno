"""Serve on-demand schedules, or use --minute to run a paid greeting every minute."""

import argparse
import os
import time
from contextlib import closing

import httpx
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.scheduler import ScheduleManager

BASE_URL = "http://127.0.0.1:7777"
DATABASE_URL = os.getenv(
    "SCHEDULER_DEMO_DB_URL",
    "postgresql+psycopg://ai:ai@localhost:5532/ai",
)
AGENT_ID = "scheduled-greeter"
OS_ID = "scheduler-agent-os"
SCHEDULE_NAME = "natural-minute-greeting"
SCHEDULER_POLL_INTERVAL_SECONDS = 5
SCHEDULE_TIMEOUT_SECONDS = 120
OBSERVER_MARGIN_SECONDS = 15
OBSERVER_TIMEOUT_SECONDS = (
    60
    + SCHEDULER_POLL_INTERVAL_SECONDS
    + SCHEDULE_TIMEOUT_SECONDS
    + OBSERVER_MARGIN_SECONDS
)


def seed_schedule(manager: ScheduleManager) -> str:
    """Allow time for the server to start before the next minute boundary."""
    seconds_to_next_minute = 60 - (int(time.time()) % 60)
    if seconds_to_next_minute < 12:
        time.sleep(seconds_to_next_minute + 1)

    schedule = manager.create(
        name=SCHEDULE_NAME,
        cron="* * * * *",
        endpoint=f"/agents/{AGENT_ID}/runs",
        description="A naturally firing one-minute AgentOS schedule.",
        payload={
            "message": "Confirm that this naturally scheduled run fired.",
            "session_id": "natural-scheduler-session",
        },
        timezone="UTC",
        timeout_seconds=SCHEDULE_TIMEOUT_SECONDS,
    )
    print(f"Seeded schedule: {schedule.id}")
    print(f"First due time: {schedule.next_run_at}")
    return schedule.id


def watch_natural_run() -> None:
    """Wait for the poller to create a new persisted schedule-run row."""
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        schedules = client.get("/schedules")
        schedules.raise_for_status()
        schedule = next(
            (row for row in schedules.json()["data"] if row["name"] == SCHEDULE_NAME),
            None,
        )
        if not schedule:
            raise RuntimeError(
                "Start 01_run_in_agentos.py with --minute for this observer."
            )

        path = f"/schedules/{schedule['id']}/runs"
        initial = client.get(path)
        initial.raise_for_status()
        previous = {row["id"] for row in initial.json()["data"]}

        print("Waiting for the next minute greeting...")
        deadline = time.monotonic() + OBSERVER_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            response = client.get(path)
            response.raise_for_status()
            for run in response.json()["data"]:
                if run["id"] in previous or run["status"] == "running":
                    continue
                if run["status"] != "success":
                    raise RuntimeError(
                        f"Schedule ended with {run['status']}: {run.get('error')}"
                    )
                print(f"Schedule run {run['id']} completed. Agent run: {run['run_id']}")
                return
            time.sleep(2)
    raise TimeoutError("No new greeting finished in time.")


def serve(every_minute: bool) -> None:
    db = PostgresDb(
        id="scheduler-agent-os-db",
        db_url=DATABASE_URL,
        schedules_table="agent_os_scheduler_schedules",
        schedule_runs_table="agent_os_scheduler_runs",
    )

    scheduled_agent = Agent(
        id=AGENT_ID,
        name="Scheduled Greeter",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Reply with one concise sentence confirming the scheduled run.",
    )

    agent_os = AgentOS(
        id=OS_ID,
        description="AgentOS with a Postgres-backed schedule poller.",
        agents=[scheduled_agent],
        db=db,
        scheduler=True,
        telemetry=False,
        scheduler_poll_interval=SCHEDULER_POLL_INTERVAL_SECONDS,
        scheduler_base_url=BASE_URL,
    )
    app = agent_os.get_app()

    with closing(ScheduleManager(db)) as manager:
        if manager.list(limit=1):
            raise RuntimeError(
                "Use a fresh development database with an empty schedule table."
            )
        schedule_id = seed_schedule(manager) if every_minute else None
        try:
            agent_os.serve(app=app, host="127.0.0.1", port=7777)
        finally:
            if schedule_id is not None:
                manager.delete(schedule_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--minute",
        action="store_true",
        help="Schedule a paid greeting every minute until stopped.",
    )
    mode.add_argument(
        "--demo", action="store_true", help="Watch an existing minute schedule."
    )
    args = parser.parse_args()
    if args.demo:
        watch_natural_run()
    else:
        serve(args.minute)
