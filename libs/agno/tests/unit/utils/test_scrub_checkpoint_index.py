"""The stored checkpoint index points at the same message after the storage scrub drops messages."""

from agno.models.message import Message
from agno.os.checkpoints import list_run_checkpoints
from agno.run import RunStatus
from agno.run.agent import RunOutput
from agno.utils.agent import scrub_history_messages_from_run_output, scrub_tool_results_from_run_output


def _run() -> RunOutput:
    messages = [
        Message(role="system", content="sys"),
        Message(role="user", content="earlier", from_history=True),
        Message(role="assistant", content="earlier answer", from_history=True),
        Message(role="user", content="go"),
        Message(
            role="assistant",
            tool_calls=[{"id": "c1", "type": "function", "function": {"name": "a", "arguments": "{}"}}],
        ),
        Message(role="tool", tool_call_id="c1", content="a done"),
        Message(
            role="assistant",
            tool_calls=[{"id": "c2", "type": "function", "function": {"name": "b", "arguments": "{}"}}],
        ),
    ]
    return RunOutput(
        run_id="r", session_id="s", status=RunStatus.running, messages=messages, last_checkpoint_at_message_index=6
    )


def test_history_scrub_keeps_the_index_on_the_same_message():
    run = _run()
    checkpoint_message = run.messages[5]  # type: ignore[index]

    scrub_history_messages_from_run_output(run)

    assert run.last_checkpoint_at_message_index == 4
    assert run.messages[3] is checkpoint_message  # type: ignore[index]
    assert [entry["message_index"] for entry in list_run_checkpoints(run)] == [4, 5]


def test_tool_scrub_keeps_the_index_on_the_same_boundary():
    run = _run()

    scrub_tool_results_from_run_output(run)

    assert [m.content for m in run.messages] == ["sys", "earlier", "earlier answer", "go", None]  # type: ignore[union-attr]
    assert run.last_checkpoint_at_message_index == 4


def test_run_without_a_checkpoint_is_left_without_one():
    run = _run()
    run.last_checkpoint_at_message_index = None

    scrub_history_messages_from_run_output(run)

    assert run.last_checkpoint_at_message_index is None
