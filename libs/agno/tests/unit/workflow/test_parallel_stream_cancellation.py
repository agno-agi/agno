"""Cancelling a run while a Parallel step streams has to finish the run: the
parallel consumer waits for one report per branch, so a cancelled branch that
only re-raises leaves it waiting for a report that never comes."""

import asyncio

import pytest

from agno.db.in_memory import InMemoryDb
from agno.run.cancel import acancel_run
from agno.run.workflow import WorkflowCancelledEvent
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput
from agno.workflow.workflow import Workflow


async def _slow(step_input: StepInput):
    for _ in range(40):
        await asyncio.sleep(0.05)
        yield "tick"
    yield StepOutput(content="done")


async def _fast(step_input: StepInput) -> StepOutput:
    return StepOutput(content="fast")


@pytest.mark.asyncio
async def test_cancel_during_parallel_stream_finishes_the_run():
    workflow = Workflow(
        id="wf-parallel-cancel",
        name="wf-parallel-cancel",
        db=InMemoryDb(),
        steps=[
            Parallel(Step(name="a", executor=_slow), Step(name="b", executor=_slow), name="P"),
            Step(name="after", executor=_fast),
        ],
    )

    events = []
    run_id = None

    async def consume():
        nonlocal run_id
        async for event in workflow.arun("go", stream=True, stream_events=True):
            run_id = run_id or getattr(event, "run_id", None)
            events.append(event)

    consumer = asyncio.create_task(consume())
    while run_id is None:
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.2)
    await acancel_run(run_id)

    await asyncio.wait_for(consumer, timeout=5)

    assert any(isinstance(event, WorkflowCancelledEvent) for event in events)
