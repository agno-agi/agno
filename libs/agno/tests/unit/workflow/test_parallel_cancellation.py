"""Cancellation in streaming and non-streaming async parallel workflows."""

import asyncio

import pytest

from agno.exceptions import RunCancelledException
from agno.run.base import RunStatus
from agno.run.workflow import StepProgressEvent, WorkflowCancelledEvent, WorkflowCompletedEvent
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput, StepProgress
from agno.workflow.workflow import Workflow


@pytest.mark.asyncio
async def test_parallel_cancellation_stops_non_streaming_workflow():
    following_step_ran = False

    async def cancel(step_input: StepInput):
        raise RunCancelledException("Branch cancelled")

    async def finish(step_input: StepInput):
        return StepOutput(content="Done")

    async def following_step(step_input: StepInput):
        nonlocal following_step_ran
        following_step_ran = True
        return StepOutput(content="Unexpected")

    workflow = Workflow(
        name="Parallel cancellation",
        steps=[
            Parallel(Step(name="Finish", executor=finish), Step(name="Cancel", executor=cancel)),
            Step(name="Next", executor=following_step),
        ],
        telemetry=False,
    )

    result = await workflow.arun(input="go", stream=False)
    assert result.status == RunStatus.cancelled
    assert not following_step_ran


@pytest.mark.asyncio
async def test_cancel_parallel_stream_stops_sibling_before_terminal_events():
    sibling_started = asyncio.Event()
    sibling_stopped = asyncio.Event()
    resume = asyncio.Event()

    async def streaming_step(step_input: StepInput):
        await sibling_started.wait()
        yield StepProgress(content="Started")
        await resume.wait()
        yield StepProgress(content="Next batch")

    async def slow_step(step_input: StepInput):
        sibling_started.set()
        try:
            await asyncio.Event().wait()
        finally:
            sibling_stopped.set()

    workflow = Workflow(
        name="Parallel cancellation",
        steps=[Parallel(Step(name="Stream", executor=streaming_step), Step(name="Slow", executor=slow_step))],
        telemetry=False,
    )

    async def consume():
        terminal_events = []
        async for event in workflow.arun(input="go", stream=True, stream_events=True):
            if isinstance(event, StepProgressEvent):
                assert await workflow.acancel_run(event.run_id)
                resume.set()
            elif isinstance(event, (WorkflowCancelledEvent, WorkflowCompletedEvent)):
                assert sibling_stopped.is_set()
                terminal_events.append(type(event))
        return terminal_events

    assert await asyncio.wait_for(consume(), timeout=3) == [WorkflowCancelledEvent, WorkflowCompletedEvent]


@pytest.mark.asyncio
async def test_cancel_parallel_consumer_stops_worker():
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def worker(step_input: StepInput):
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            stopped.set()

    parallel = Parallel(Step(name="Worker", executor=worker))

    async def consume():
        async for _ in parallel.aexecute_stream(StepInput(input="go")):
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(started.wait(), timeout=3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=3)
    assert stopped.is_set()
