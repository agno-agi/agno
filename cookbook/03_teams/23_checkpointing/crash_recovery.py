"""Stop a worker after a delegation and resume its team from SQLite."""

import asyncio
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunErrorEvent as MemberError
from agno.run.base import RunStatus
from agno.run.team import RunCancelledEvent, RunErrorEvent, TeamRunOutput
from agno.team import Team

CRASH_EXIT = 70


def lookup_order(order_id: str) -> str:
    """Read a sample shipping update."""
    return "Parcel 42 is out for delivery." if order_id == "42" else "Unknown order."


def build_team(db: SqliteDb) -> Team:
    from agno.models.openai import OpenAIResponses

    tracker = Agent(
        id="tracker",
        name="Parcel Tracker",
        model="openai:gpt-6.1-terra",
        tools=[lookup_order],
        db=db,
        instructions="Use lookup_order to find the parcel's status.",
    )
    return Team(
        id="shipping",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[tracker],
        db=db,
        checkpoint="tool-batch",
        instructions="""\
Delegate tracking requests to the Parcel Tracker.
If a result is already present, summarize it without delegating again.
""",
    )


async def _worker() -> None:
    path = Path("shipping.db")
    path.touch(exist_ok=False)
    team = build_team(SqliteDb(db_file=str(path)))
    async for event in team.arun(
        "Where is parcel 42?",
        session_id="orders",
        run_id="tracking",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, (RunErrorEvent, MemberError)):
            raise RuntimeError(event.content)
        if isinstance(event, RunCancelledEvent):
            raise RuntimeError(event.reason or "Worker cancelled.")

        saved = await team.aget_run_output(run_id="tracking", session_id="orders")
        if (
            isinstance(saved, TeamRunOutput)
            and saved.status == RunStatus.running
            and saved.tools
            and saved.tools[-1].result
        ):
            # Simulate an abrupt exit in the child only, without graceful cancellation.
            os._exit(CRASH_EXIT)
    raise RuntimeError("No delegation checkpoint was saved.")


async def recover(path: Path) -> None:
    with closing(SqliteDb(db_file=str(path))) as db:
        team = build_team(db)
        saved = await team.aget_run_output(run_id="tracking", session_id="orders")
        if (
            not isinstance(saved, TeamRunOutput)
            or saved.status != RunStatus.running
            or not saved.tools
            or not saved.tools[-1].result
        ):
            raise RuntimeError("Expected a running team checkpoint with a delegation.")
        print("Saved:", saved.run_id, saved.status.value, saved.tools[-1].result)
        print("Checkpoint message:", saved.last_checkpoint_at_message_index)

        result = await team.acontinue_run(run_id=saved.run_id, session_id="orders")
        result.raise_for_status()
        for member in result.member_responses:
            member.raise_for_status()
        print("Resumed:", result.run_id, result.status.value)
        print(result.content)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        asyncio.run(_worker())
    else:
        with TemporaryDirectory() as folder:
            process = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--worker"],
                cwd=folder,
                timeout=90,
            )
            if process.returncode != CRASH_EXIT:
                raise RuntimeError("The worker did not stop at a checkpoint.")
            asyncio.run(recover(Path(folder) / "shipping.db"))
