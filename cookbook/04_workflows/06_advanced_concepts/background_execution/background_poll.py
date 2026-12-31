"""Poll a background workflow for a weekly library report."""

import asyncio
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from agno.workflow import Step, StepInput, StepOutput, Workflow


async def collect(step_input: StepInput) -> StepOutput:
    # Give the poller time to see the run before this local step finishes.
    await asyncio.sleep(0.5)
    counts = [int(value) for value in str(step_input.input).split()]
    return StepOutput(content=counts)


def summarize(step_input: StepInput) -> StepOutput:
    counts = step_input.previous_step_content
    if not isinstance(counts, list):
        raise ValueError("Expected daily checkout counts.")
    return StepOutput(content=f"{sum(counts)} checkouts over {len(counts)} days.")


async def wait_for_report(workflow: Workflow, run_id: str, session_id: str) -> None:
    previous = None
    while True:
        result = await workflow.aget_run(run_id, session_id=session_id)
        if result is not None and result.status != previous:
            previous = result.status
            print("Status", result.status.value)
            if result.status not in (RunStatus.pending, RunStatus.running):
                result.raise_for_status()
                print(result.content)
                return
        await asyncio.sleep(0.2)


async def main(db: SqliteDb) -> None:
    workflow = Workflow(
        name="Library report",
        db=db,
        steps=[
            Step(name="Collect", executor=collect, max_retries=0),
            Step(name="Summarize", executor=summarize, max_retries=0),
        ],
    )
    started = await workflow.arun("12 18 15 21 14", background=True)
    print("Run", started.run_id, "in session", started.session_id)
    if not started.run_id or not started.session_id:
        raise RuntimeError("Missing run or session ID.")
    try:
        await asyncio.wait_for(
            wait_for_report(workflow, started.run_id, started.session_id), timeout=10
        )
    except asyncio.TimeoutError as exc:
        raise SystemExit("Stopped waiting after 10 seconds.") from exc


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/library.db")) as db,
    ):
        asyncio.run(main(db))
