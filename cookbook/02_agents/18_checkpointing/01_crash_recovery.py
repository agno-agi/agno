"""Stop a worker after a tool checkpoint and resume the saved run in SQLite."""

import asyncio
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunCancelledEvent, RunErrorEvent
from agno.run.base import RunStatus

CRASH_EXIT = 70


def lookup_order(order_id: str) -> str:
    """Look up a sample shipment."""
    return "Parcel 42 is out for delivery." if order_id == "42" else "Unknown order."


def build_agent(db: SqliteDb) -> Agent:
    return Agent(
        id="delivery-desk",
        # Resume from the saved messages without relying on a provider response ID.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        db=db,
        checkpoint="tool-batch",
        tools=[lookup_order],
        instructions="""Use lookup_order to check the shipment.
If the answer is already in the tool results, summarize it without another lookup.""",
    )


async def worker(path: str) -> None:
    db = SqliteDb(db_file=path)
    agent = build_agent(db)
    async for event in agent.arun(
        "Where is order 42?",
        run_id="delivery",
        session_id="orders",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunCancelledEvent):
            raise RuntimeError(event.reason or "Worker cancelled.")
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        saved = await agent.aget_run_output(run_id="delivery", session_id="orders")
        if saved and saved.status == RunStatus.running and saved.tools:
            # Only this child exits without running the agent's cleanup handlers.
            os._exit(CRASH_EXIT)
    raise RuntimeError("The worker finished without a tool checkpoint.")


async def recover(path: str) -> None:
    with closing(SqliteDb(db_file=path)) as db:
        agent = build_agent(db)
        saved = await agent.aget_run_output(run_id="delivery", session_id="orders")
        if not saved or saved.status != RunStatus.running or not saved.tools:
            raise RuntimeError("Expected a running checkpoint with a tool result.")
        print("Saved:", saved.run_id, saved.status.value, saved.tools[0].result)

        result = await agent.acontinue_run(run_id="delivery", session_id="orders")
        result.raise_for_status()
        print("Resumed:", result.run_id, result.status.value)
        print(result.content)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        asyncio.run(worker(sys.argv[2]))
    else:
        with TemporaryDirectory() as folder:
            database = str(Path(folder) / "orders.db")
            process = subprocess.run(
                [sys.executable, __file__, "--worker", database], timeout=90
            )
            if process.returncode != CRASH_EXIT:
                raise RuntimeError("The worker did not stop at a checkpoint.")
            asyncio.run(recover(database))
