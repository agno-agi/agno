"""Regression test for https://github.com/agno-agi/agno/issues/12283

Parallel.aexecute_stream hangs forever when the run is cancelled because
the inner coroutine re-raises RunCancelledException without signalling
the event_queue consumer, which waits for a 'complete' message forever.
"""

import asyncio

import pytest

from agno.exceptions import RunCancelledException
from agno.run.cancel import cancel_run, cleanup_run, raise_if_cancelled
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput

RUN_ID = "parallel-cancel-stream-repro"


def _cancelled_step() -> Step:
    def executor(step_input: StepInput) -> StepOutput:
        raise_if_cancelled(RUN_ID)
        return StepOutput(step_name="cancelled", content="unreachable")

    return Step(name="cancelled", executor=executor)


def _healthy_step() -> Step:
    def executor(step_input: StepInput) -> StepOutput:
        return StepOutput(step_name="healthy", content="ok")

    return Step(name="healthy", executor=executor)


class TestParallelCancelStream:
    def setup_method(self):
        cleanup_run(RUN_ID)

    def teardown_method(self):
        cleanup_run(RUN_ID)

    @pytest.mark.asyncio
    async def test_aexecute_stream_raises_when_cancelled(self):
        """aexecute_stream must raise RunCancelledException promptly when a
        parallel step observes the cancellation, instead of hanging forever."""
        parallel = Parallel(_cancelled_step(), _healthy_step())
        cancel_run(RUN_ID)

        with pytest.raises(RunCancelledException):

            async def consume():
                async for _ in parallel.aexecute_stream(StepInput(input="x")):
                    pass

            # Safety: if the fix is absent the generator hangs forever.
            await asyncio.wait_for(consume(), timeout=5.0)
