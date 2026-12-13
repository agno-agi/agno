"""Anthropic async tools: a tool_result block carries the status the tool reported.

With async tools a tool answers its call right away with status "running" and sends the
final result later for the same tool_use_id. The status is Anthropic-only, so it travels in
``Message.provider_data`` and must reach the wire on the tool_result block; anything the API
does not document has to be dropped rather than sent, because the API rejects the request.
"""

import pytest

pytest.importorskip("anthropic")

from agno.models.message import Message
from agno.utils.models.claude import format_messages


def _tool_result_block(message: Message) -> dict:
    chat_messages, _ = format_messages([message])
    assert len(chat_messages) == 1
    blocks = chat_messages[0]["content"]
    assert isinstance(blocks, list)
    assert len(blocks) == 1
    return blocks[0]


@pytest.mark.parametrize("status", ["running", "completed", "failed"])
def test_tool_result_carries_status(status):
    message = Message(
        role="tool",
        tool_call_id="toolu_01",
        content="Started job 12. The tests are still running.",
        provider_data={"tool_result_status": status},
    )

    block = _tool_result_block(message)

    assert block["type"] == "tool_result"
    assert block["tool_use_id"] == "toolu_01"
    assert block["status"] == status


def test_tool_result_without_status_is_unchanged():
    message = Message(role="tool", tool_call_id="toolu_01", content="227 passed")

    block = _tool_result_block(message)

    assert block == {"type": "tool_result", "tool_use_id": "toolu_01", "content": "227 passed"}


def test_tool_result_ignores_unknown_status():
    message = Message(
        role="tool",
        tool_call_id="toolu_01",
        content="done",
        provider_data={"tool_result_status": "finished"},
    )

    block = _tool_result_block(message)

    assert "status" not in block


def test_tool_result_status_survives_a_block_list_content():
    message = Message(
        role="tool",
        tool_call_id="toolu_01",
        content=[{"type": "text", "text": "Started job 12."}],
        provider_data={"tool_result_status": "running"},
    )

    block = _tool_result_block(message)

    assert block["status"] == "running"
    assert block["content"] == [{"type": "text", "text": "Started job 12."}]


def test_tool_result_status_does_not_leak_onto_other_provider_data():
    message = Message(
        role="tool",
        tool_call_id="toolu_01",
        content="done",
        provider_data={"server_tool_blocks": []},
    )

    block = _tool_result_block(message)

    assert "status" not in block
