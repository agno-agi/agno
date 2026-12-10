"""Regression tests for Parallel.aexecute_stream cancellation handling (#12283)."""

import asyncio

import pytest

from agno.db.in_memory import InMemoryDb
from agno.exceptions import RunCancelledException
from agno.run.base import RunStatus
from agno.run.cancel import cancel_run, cleanup_run, raise_if_cancelled
from agno.run.workflow import WorkflowCancelledEvent
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput
from agno.workflow.workflow import Workflow


@pytest.mark.asyncio
async def test_parallel_aexecute_stream_propagates_run_cancelled():
    """Parallel.aexecute_stream must raise RunCancelledException instead of hanging."""
    run_id = "test-parallel-aexecute-stream-cancel"

    def cancelled_branch(step_input: StepInput) -> StepOutput:
        raise_if_cancelled(run_id)
        return StepOutput(content="unreachable")

    def healthy_branch(step_input: StepInput) -> StepOutput:
        return StepOutput(content="healthy")

    parallel = Parallel(
        Step(name="cancelled", executor=cancelled_branch),
        Step(name="healthy", executor=healthy_branch),
    )

    cancel_run(run_id)
    try:

        async def consume():
            async for _ in parallel.aexecute_stream(StepInput(input="x")):
                pass

        with pytest.raises(RunCancelledException):
            await asyncio.wait_for(consume(), timeout=2.0)
    finally:
        cleanup_run(run_id)


@pytest.mark.asyncio
async def test_parallel_aexecute_stream_cancels_sibling_tasks_promptly():
    """When one branch raises RunCancelledException, sibling tasks are cancelled promptly."""
    sibling_cancelled = asyncio.Event()

    async def cancelled_branch(step_input: StepInput) -> StepOutput:
        raise RunCancelledException("cancelled")

    async def slow_branch(step_input: StepInput) -> StepOutput:
        try:
            await asyncio.Event().wait()
            return StepOutput(content="unreachable")
        except asyncio.CancelledError:
            sibling_cancelled.set()
            raise

    parallel = Parallel(
        Step(name="cancelled", executor=cancelled_branch),
        Step(name="slow", executor=slow_branch),
    )

    async def consume():
        async for _ in parallel.aexecute_stream(StepInput(input="x")):
            pass

    with pytest.raises(RunCancelledException):
        await asyncio.wait_for(consume(), timeout=2.0)

    assert sibling_cancelled.is_set()


@pytest.mark.asyncio
async def test_workflow_arun_stream_with_parallel_cancellation():
    """Workflow.arun(stream=True) finishes with cancelled status when a Parallel branch is cancelled."""

    async def cancelled_branch(step_input: StepInput) -> StepOutput:
        raise RunCancelledException("cancelled during parallel step")

    async def healthy_branch(step_input: StepInput) -> StepOutput:
        return StepOutput(content="healthy")

    workflow = Workflow(
        id="wf-parallel-cancel",
        name="wf-parallel-cancel",
        db=InMemoryDb(),
        steps=[
            Parallel(
                Step(name="cancelled", executor=cancelled_branch),
                Step(name="healthy", executor=healthy_branch),
            )
        ],
    )

    async def consume():
        events = []
        async for event in workflow.arun(input="go", session_id="s-parallel-cancel", stream=True):
            events.append(event)
        return events

    events = await asyncio.wait_for(consume(), timeout=2.0)
    assert any(isinstance(e, WorkflowCancelledEvent) for e in events)
    session = await workflow.aget_session(session_id="s-parallel-cancel")
    assert session is not None
    assert session.runs[-1].status == RunStatus.cancelled
