"""Regression tests for Loop(forward_iteration_output=True) across multi-step iterations."""

import pytest

from agno.workflow import Loop, Step, Workflow
from agno.workflow.types import StepInput, StepOutput

EXPECTED_CALLS = [
    ("draft", None),
    ("critique", "draft-v1"),
    ("draft", "critique-v1"),
    ("critique", "draft-v2"),
    ("draft", "critique-v2"),
    ("critique", "draft-v3"),
]


def _make_workflow(calls: list[tuple[str, object]]) -> Workflow:
    def draft(step_input: StepInput) -> StepOutput:
        n = sum(1 for name, _ in calls if name == "draft") + 1
        assert step_input.get_last_step_content() == step_input.previous_step_content
        calls.append(("draft", step_input.previous_step_content))
        return StepOutput(content=f"draft-v{n}")

    def critique(step_input: StepInput) -> StepOutput:
        n = sum(1 for name, _ in calls if name == "critique") + 1
        calls.append(("critique", step_input.previous_step_content))
        return StepOutput(content=f"critique-v{n}")

    return Workflow(
        name="loop-forward-test",
        steps=[
            Loop(
                name="refine",
                steps=[Step("draft", executor=draft), Step("critique", executor=critique)],
                max_iterations=3,
                forward_iteration_output=True,
            )
        ],
    )


def test_loop_forward_iteration_output_sync_and_stream() -> None:
    sync_calls: list[tuple[str, object]] = []
    _make_workflow(sync_calls).run("topic")
    assert sync_calls == EXPECTED_CALLS

    stream_calls: list[tuple[str, object]] = []
    list(_make_workflow(stream_calls).run("topic", stream=True))
    assert stream_calls == EXPECTED_CALLS


@pytest.mark.asyncio
async def test_loop_forward_iteration_output_async_and_stream() -> None:
    async_calls: list[tuple[str, object]] = []
    await _make_workflow(async_calls).arun("topic")
    assert async_calls == EXPECTED_CALLS

    astream_calls: list[tuple[str, object]] = []
    async for _ in _make_workflow(astream_calls).arun("topic", stream=True):
        pass
    assert astream_calls == EXPECTED_CALLS
