"""Which stored runs a queue retry may resume, and from which message."""

from typing import Any, List, Optional

import pytest

from agno.models.message import Message
from agno.models.response import ToolExecution
from agno.os.checkpoints import resumable_checkpoint_index
from agno.run import RunStatus
from agno.run.agent import RunOutput
from agno.run.requirement import RunRequirement


def _call(call_id: str) -> Message:
    return Message(
        role="assistant",
        tool_calls=[{"id": call_id, "type": "function", "function": {"name": "create_record", "arguments": "{}"}}],
    )


def _result(call_id: str) -> Message:
    return Message(role="tool", tool_call_id=call_id, content="done")


def _run(
    messages: List[Message],
    index: Optional[int],
    status: RunStatus = RunStatus.running,
    **fields: Any,
) -> RunOutput:
    return RunOutput(
        run_id="r1",
        session_id="s1",
        status=status,
        messages=messages,
        last_checkpoint_at_message_index=index,
        **fields,
    )


ONE_BATCH = [Message(role="user", content="go"), _call("c1"), _result("c1")]


@pytest.mark.parametrize("status", [RunStatus.running, RunStatus.error])
def test_run_stopped_after_a_finished_batch_resumes_from_it(status: RunStatus):
    assert resumable_checkpoint_index(_run(ONE_BATCH, 3, status)) == 3


def test_status_read_back_as_text_counts():
    run = _run(ONE_BATCH, 3)
    run.status = "RUNNING"  # type: ignore[assignment]

    assert resumable_checkpoint_index(run) == 3


@pytest.mark.parametrize(
    "status", [RunStatus.pending, RunStatus.paused, RunStatus.completed, RunStatus.cancelled, RunStatus.regenerated]
)
def test_run_that_is_not_mid_flight_does_not_resume(status: RunStatus):
    assert resumable_checkpoint_index(_run(ONE_BATCH, 3, status)) is None


@pytest.mark.parametrize("index", [None, 0, -1, 4, True])
def test_no_usable_index_does_not_resume(index: Any):
    assert resumable_checkpoint_index(_run(ONE_BATCH, index)) is None


def test_missing_run_does_not_resume():
    assert resumable_checkpoint_index(None) is None


def test_messages_after_the_checkpoint_are_left_out():
    messages = [*ONE_BATCH, _call("c2")]

    assert resumable_checkpoint_index(_run(messages, 3)) == 3


def test_index_inside_a_batch_snaps_back_to_the_last_finished_one():
    messages = [*ONE_BATCH, _call("c2"), _result("c2")]

    assert resumable_checkpoint_index(_run(messages, 4)) == 3


def test_checkpoint_that_ends_on_an_unanswered_tool_call_snaps_back():
    messages = [*ONE_BATCH, _call("c2")]

    assert resumable_checkpoint_index(_run(messages, 4)) == 3


def test_tool_call_that_reuses_an_answered_id_is_not_taken_as_answered():
    messages = [*ONE_BATCH, _call("c1"), _result("c1")]

    assert resumable_checkpoint_index(_run(messages, 4)) == 3


def test_nothing_finished_before_the_checkpoint_does_not_resume():
    messages = [Message(role="user", content="go"), _call("c1")]

    assert resumable_checkpoint_index(_run(messages, 2)) is None


def test_run_marked_not_to_be_retried_does_not_resume():
    assert resumable_checkpoint_index(_run(ONE_BATCH, 3, RunStatus.error, metadata={"retryable": False})) is None


def test_run_waiting_on_a_person_does_not_resume():
    waiting = RunRequirement(
        tool_execution=ToolExecution(tool_call_id="c1", tool_name="create_record", requires_confirmation=True)
    )

    assert resumable_checkpoint_index(_run(ONE_BATCH, 3, requirements=[waiting])) is None


def test_answered_requirement_does_not_block_a_resume():
    answered = RunRequirement(
        tool_execution=ToolExecution(tool_call_id="c1", tool_name="create_record", requires_confirmation=True)
    )
    answered.confirm()

    assert resumable_checkpoint_index(_run(ONE_BATCH, 3, requirements=[answered])) == 3


def test_requirement_for_a_call_after_the_checkpoint_does_not_block_a_resume():
    messages = [*ONE_BATCH, _call("c2")]
    later = RunRequirement(
        tool_execution=ToolExecution(tool_call_id="c2", tool_name="create_record", requires_confirmation=True)
    )

    assert resumable_checkpoint_index(_run(messages, 3, requirements=[later])) == 3
