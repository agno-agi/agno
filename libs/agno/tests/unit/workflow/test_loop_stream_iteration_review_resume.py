"""Rejecting a Loop iteration under per-iteration review must resume a streamed
run from the paused iteration, as the non-streaming continue_run already does,
instead of restarting the loop and running past max_iterations (#9955)."""

from agno.db.in_memory import InMemoryDb
from agno.run.base import RunStatus
from agno.workflow.loop import Loop
from agno.workflow.step import Step
from agno.workflow.types import HumanReview, OnReject, StepInput
from agno.workflow.workflow import Workflow


def _workflow(calls: list, session_id: str) -> Workflow:
    def refine(step_input: StepInput) -> str:
        calls.append(len(calls) + 1)
        return f"iteration {calls[-1]}"

    return Workflow(
        name="Streaming loop iteration review",
        session_id=session_id,
        db=InMemoryDb(),
        steps=[
            Loop(
                name="refine",
                steps=[Step(name="refine-step", executor=refine)],
                max_iterations=3,
                human_review=HumanReview(requires_iteration_review=True, on_reject=OnReject.retry),
            )
        ],
        telemetry=False,
    )


def test_streaming_reject_resumes_loop_and_stops_at_max_iterations():
    calls: list = []
    workflow = _workflow(calls, "loop-stream-resume")

    list(workflow.run("start", stream=True, stream_events=True))
    for _ in range(2):
        run = workflow.get_session(session_id="loop-stream-resume").runs[-1]
        run.steps_requiring_output_review[0].reject()
        list(workflow.continue_run(run, stream=True, stream_events=True))

    run = workflow.get_session(session_id="loop-stream-resume").runs[-1]
    assert calls == [1, 2, 3]
    assert run.status == RunStatus.completed


async def test_async_streaming_reject_resumes_loop_and_stops_at_max_iterations():
    calls: list = []
    workflow = _workflow(calls, "loop-astream-resume")

    async for _ in workflow.arun("start", stream=True, stream_events=True):
        pass
    for _ in range(2):
        run = workflow.get_session(session_id="loop-astream-resume").runs[-1]
        run.steps_requiring_output_review[0].reject()
        async for _ in await workflow.acontinue_run(run, stream=True, stream_events=True):
            pass

    run = workflow.get_session(session_id="loop-astream-resume").runs[-1]
    assert calls == [1, 2, 3]
    assert run.status == RunStatus.completed
