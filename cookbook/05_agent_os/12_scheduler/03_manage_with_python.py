"""
Manage Schedules with Python
============================

Move a weekday digest to a new time, then remove the demo rows.
Use a dedicated PostgreSQL database without an active scheduler.
Run with --async to use the asynchronous driver.
"""

import argparse
import asyncio
import os
from contextlib import ExitStack
from uuid import uuid4

from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.scheduler import ScheduleManager

SCHEDULES = "python_scheduler_schedules"
RUNS = "python_scheduler_runs"
ENDPOINT = "/agents/research-agent/runs"
TIMEZONE = "America/New_York"


def run_sync(cron: str) -> None:
    db = PostgresDb(
        db_url=os.getenv(
            "SCHEDULER_DEMO_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        ),
        schedules_table=SCHEDULES,
        schedule_runs_table=RUNS,
    )
    manager = ScheduleManager(db)
    owner = f"demo-{uuid4().hex}"
    with ExitStack() as cleanup:
        cleanup.callback(db.close)
        cleanup.callback(manager.close)
        digest = manager.create(
            user_id=owner,
            name="morning-digest",
            cron="0 7 * * 1-5",
            timezone=TIMEZONE,
            endpoint=ENDPOINT,
            payload={"message": "Summarize the morning research."},
            timeout_seconds=180,
            max_retries=2,
            retry_delay_seconds=15,
        )
        cleanup.callback(manager.delete, digest.id, user_id=owner)
        review = manager.create(
            user_id=owner,
            name="weekly-review",
            cron="0 16 * * 5",
            endpoint="/teams/review-team/runs",
            payload={"message": "Review this week's research."},
            enabled_on_create=False,
        )
        cleanup.callback(manager.delete, review.id, user_id=owner)
        for page in (1, 2):
            schedules = manager.list(user_id=owner, limit=1, page=page)
            print(f"Page {page}:", [row.name for row in schedules])

        print("Before:", digest.cron, TIMEZONE)
        manager.disable(digest.id, user_id=owner)
        manager.update(digest.id, user_id=owner, cron=cron)
        updated = manager.enable(digest.id, user_id=owner)
        if updated:
            print(
                "After:",
                updated.cron,
                updated.timezone,
                "Next run:",
                updated.next_run_at,
            )
        print("Runs:", len(manager.get_runs(digest.id, user_id=owner)))


async def run_async(cron: str) -> None:
    db = AsyncPostgresDb(
        db_url=os.getenv(
            "SCHEDULER_DEMO_ASYNC_DB_URL",
            "postgresql+psycopg_async://ai:ai@localhost:5532/ai",
        ),
        schedules_table=SCHEDULES,
        schedule_runs_table=RUNS,
    )
    manager = ScheduleManager(db)
    owner = f"demo-{uuid4().hex}"
    try:
        digest = await manager.acreate(
            user_id=owner,
            name="morning-digest",
            cron="0 7 * * 1-5",
            timezone=TIMEZONE,
            endpoint=ENDPOINT,
            payload={"message": "Summarize the morning research."},
        )
        try:
            rows = await manager.alist(user_id=owner, limit=1, page=1)
            print("Page 1:", [row.name for row in rows])
            print("Before:", digest.cron, TIMEZONE)
            await manager.adisable(digest.id, user_id=owner)
            await manager.aupdate(digest.id, user_id=owner, cron=cron)
            await manager.aenable(digest.id, user_id=owner)
            updated = await manager.aget(digest.id, user_id=owner)
            if updated:
                print(
                    "After:",
                    updated.cron,
                    updated.timezone,
                    "Next run:",
                    updated.next_run_at,
                )
            print("Runs:", len(await manager.aget_runs(digest.id, user_id=owner)))
        finally:
            await manager.adelete(digest.id, user_id=owner)
    finally:
        manager.close()
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--cron", default="0 8 * * 1-5", help="New local time for the digest."
    )
    args = parser.parse_args()
    if args.use_async:
        asyncio.run(run_async(args.cron))
    else:
        run_sync(args.cron)
