"""Poll a background run, then cancel two more runs at different stages."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus


async def show_result(
    agent: Agent, started: RunOutput, *, cancel_when_running: bool = False
) -> None:
    """Read the saved status until the run finishes or the polling window ends."""
    if not started.run_id:
        raise RuntimeError("The background run returned no ID.")
    print("Run:", started.run_id, "Session:", started.session_id)
    previous = None
    for _ in range(60):
        result = await agent.aget_run_output(
            run_id=started.run_id, session_id=started.session_id
        )
        if result is not None:
            if result.status != previous:
                print("Status:", result.status.value)
                previous = result.status
            if result.status == RunStatus.completed:
                if cancel_when_running:
                    print("The draft finished before the cancellation request.")
                print(result.content)
                return
            if result.status == RunStatus.cancelled:
                return
            if result.status not in (RunStatus.pending, RunStatus.running):
                raise RuntimeError(f"Run {result.status.value}: {result.content}")
            if cancel_when_running and result.status == RunStatus.running:
                print("Requesting cancellation")
                await agent.acancel_run(started.run_id)
                cancel_when_running = False
        await asyncio.sleep(0.5)
    await agent.acancel_run(started.run_id)
    raise TimeoutError(f"Requested cancellation after waiting for {started.run_id}.")


async def main(folder: str) -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file=str(Path(folder) / "runs.db")),
    )

    print("Poll for a summary")
    summary = await agent.arun(
        "Summarize in one sentence: The museum reopens Friday with a new space gallery.",
        background=True,
    )
    await show_result(agent, summary)

    print("\nRequest cancellation while a draft is in progress")
    draft = await agent.arun(
        "Write a short opening speech for the museum's new space gallery.",
        background=True,
    )
    await show_result(agent, draft, cancel_when_running=True)

    print("\nCancel before submitting")
    run_id = str(uuid4())
    await agent.acancel_run(run_id)
    skipped = await agent.arun(
        "Draft an invitation for the opening.", run_id=run_id, background=True
    )
    await show_result(agent, skipped)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        asyncio.run(main(folder))
