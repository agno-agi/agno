"""Regression test for https://github.com/agno-agi/agno/issues/12284

Parallel.aexecute must propagate RunCancelledException from a branch instead
of converting it into a failed StepOutput, matching the sync execute().
"""

import pytest

from agno.exceptions import RunCancelledException
from agno.run.cancel import cancel_run, cleanup_run, raise_if_cancelled
from agno.workflow.parallel import Parallel
from agno.workflow.step import Step
from agno.workflow.types import StepInput

RUN_ID = "parallel-aexecute-cancel-test"


def _cancelled_branch(step_input: StepInput) -> str:
    raise_if_cancelled(RUN_ID)
    return "unreachable"


def _healthy_branch(step_input: StepInput) -> str:
    return "healthy"


@pytest.mark.asyncio
async def test_aexecute_propagates_run_cancellation():
    parallel = Parallel(
        Step(name="cancelled", executor=_cancelled_branch),
        Step(name="healthy", executor=_healthy_branch),
    )
    cancel_run(RUN_ID)
    try:
        with pytest.raises(RunCancelledException):
            await parallel.aexecute(StepInput(input="x"))
    finally:
        cleanup_run(RUN_ID)


@pytest.mark.asyncio
async def test_aexecute_stream_propagates_run_cancellation():
    import asyncio

    parallel = Parallel(
        Step(name="cancelled", executor=_cancelled_branch),
        Step(name="healthy", executor=_healthy_branch),
    )
    cancel_run(RUN_ID)
    try:
        with pytest.raises(RunCancelledException):
            async with asyncio.timeout(5):
                async for _ in parallel.aexecute_stream(StepInput(input="x")):
                    pass
    finally:
        cleanup_run(RUN_ID)
