"""Preview a disabled eval schedule locally or run a paid suite every minute with --minute."""

import argparse
import os
import time
from contextlib import closing

import httpx
from agno.agent import Agent
from agno.db.schemas.scheduler import Schedule
from agno.db.sqlite import SqliteDb
from agno.eval import Case, EvalSuite
from agno.os import AgentOS
from agno.scheduler import ScheduleManager
from agno.tools.calculator import CalculatorTools

BASE_URL = "http://127.0.0.1:7777"
DATABASE_URL = os.getenv(
    "SCHEDULER_DEMO_DB_URL",
    "postgresql+psycopg://ai:ai@localhost:5532/ai",
)
AGENT_ID = "scheduled-math-tutor"
SUITE_ID = "nightly-math-quality"
OS_ID = "scheduler-eval-suite-os"
SCHEDULE_NAME = "natural-minute-eval-suite"
SCHEDULER_POLL_INTERVAL_SECONDS = 5
SCHEDULE_TIMEOUT_SECONDS = 180
OBSERVER_MARGIN_SECONDS = 15
OBSERVER_TIMEOUT_SECONDS = (
    60
    + SCHEDULER_POLL_INTERVAL_SECONDS
    + SCHEDULE_TIMEOUT_SECONDS
    + OBSERVER_MARGIN_SECONDS
)


def seed_schedule(manager: ScheduleManager, *, enabled: bool) -> Schedule:
    """Create a fresh schedule whose first due time follows server startup."""
    if manager.list(limit=1):
        raise RuntimeError(
            "This demo needs an empty schedule table. Use a fresh development database."
        )

    if enabled:
        # Leave time for the server to start before the first dispatch.
        seconds_to_next_minute = 60 - (int(time.time()) % 60)
        if seconds_to_next_minute < 12:
            time.sleep(seconds_to_next_minute + 1)

    return manager.create(
        enabled_on_create=enabled,
        name=SCHEDULE_NAME,
        cron="* * * * *",
        endpoint=f"/eval-suites/{SUITE_ID}/runs",
        description="A naturally firing one-minute eval suite run.",
        timezone="UTC",
        timeout_seconds=SCHEDULE_TIMEOUT_SECONDS,
    )


def watch_natural_run() -> None:
    """Wait for the poller to record a suite run, then read the eval run it ran."""
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        health_response = client.get("/health")
        health_response.raise_for_status()

        schedules_response = client.get(
            "/schedules",
            params={"limit": 100, "page": 1},
        )
        schedules_response.raise_for_status()
        schedule = next(
            (
                item
                for item in schedules_response.json()["data"]
                if item["name"] == SCHEDULE_NAME
            ),
            None,
        )
        if schedule is None:
            raise RuntimeError("Start schedule_eval_suite.py with --minute first.")

        runs_path = f"/schedules/{schedule['id']}/runs"
        initial_response = client.get(runs_path, params={"limit": 100, "page": 1})
        initial_response.raise_for_status()
        initial_ids = {run["id"] for run in initial_response.json()["data"]}

        print(f"Health: {health_response.json()['status']}")
        print(f"Schedule: {schedule['id']}")
        print("Waiting for the next natural cron firing...")

        deadline = time.monotonic() + OBSERVER_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            history_response = client.get(
                runs_path,
                params={"limit": 100, "page": 1},
            )
            history_response.raise_for_status()
            new_runs = [
                run
                for run in history_response.json()["data"]
                if run["id"] not in initial_ids
            ]
            finished = [
                run
                for run in new_runs
                if run["status"]
                in {"success", "failed", "paused", "cancelled", "timeout"}
            ]
            if finished:
                run = finished[0]
                if run["run_id"] is None:
                    raise RuntimeError(
                        f"Natural schedule run ended with {run['status']}: "
                        f"{run.get('error')}"
                    )
                # A FAIL suite fails the schedule run with "N of M cases failed".
                print(f"Schedule run: {run['id']}")
                print(f"Status: {run['status']}")
                print(f"Error: {run.get('error')}")
                eval_run_response = client.get(f"/eval-runs/{run['run_id']}")
                eval_run_response.raise_for_status()
                summary = eval_run_response.json()["eval_data"]["summary"]
                print(f"Eval run: {run['run_id']}")
                print(
                    f"Suite: {summary['status']}, "
                    f"{summary['passed']} of {summary['total']} passed"
                )
                return
            time.sleep(2)

    raise TimeoutError(
        f"No natural schedule run completed within {OBSERVER_TIMEOUT_SECONDS} seconds"
    )


def preview() -> None:
    with (
        closing(SqliteDb(db_url="sqlite:///:memory:")) as db,
        closing(ScheduleManager(db)) as manager,
    ):
        schedule = seed_schedule(manager, enabled=False)
        print("Endpoint:", schedule.endpoint)
        print("Cron:", schedule.cron, schedule.timezone)
        print("Enabled", schedule.enabled)
        print("Runs", len(manager.get_runs(schedule.id)))


def serve() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run the suite every minute.")

    from agno.db.postgres import PostgresDb

    with (
        closing(
            PostgresDb(
                id="scheduler-eval-suite-os-db",
                db_url=DATABASE_URL,
                schedules_table="eval_suite_scheduler_schedules",
                schedule_runs_table="eval_suite_scheduler_runs",
            )
        ) as db,
        closing(ScheduleManager(db)) as manager,
    ):
        math_tutor = Agent(
            id=AGENT_ID,
            name="Scheduled Math Tutor",
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[CalculatorTools()],
            instructions="Use the calculator tools for any arithmetic.",
        )

        suite = EvalSuite(
            id=SUITE_ID,
            name="Nightly math quality",
            cases=(
                Case(
                    name="multiplies",
                    agent=math_tutor,
                    input="What is 12 times 7?",
                    expected_tool_calls=("multiply",),
                ),
                Case(
                    name="adds",
                    agent=math_tutor,
                    input="What is 40 plus 2?",
                    expected_tool_calls=("add",),
                ),
            ),
        )

        agent_os = AgentOS(
            id=OS_ID,
            description="AgentOS that runs an eval suite on a schedule.",
            agents=[math_tutor],
            evals=[suite],
            db=db,
            scheduler=True,
            scheduler_poll_interval=SCHEDULER_POLL_INTERVAL_SECONDS,
            scheduler_base_url=BASE_URL,
        )
        app = agent_os.get_app()

        schedule = seed_schedule(manager, enabled=True)
        print("Seeded schedule:", schedule.id)
        print("First due time:", schedule.next_run_at)
        try:
            agent_os.serve(app=app, host="127.0.0.1", port=7777)
        finally:
            manager.delete(schedule.id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--minute",
        action="store_true",
        help="Run a paid evaluation every minute until stopped.",
    )
    mode.add_argument(
        "--demo",
        action="store_true",
        help="Observe the next suite run on the local server.",
    )
    args = parser.parse_args()
    if args.demo:
        watch_natural_run()
    elif args.minute:
        serve()
    else:
        preview()
