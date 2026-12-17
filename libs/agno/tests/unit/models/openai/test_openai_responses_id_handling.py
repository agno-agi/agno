from typing import Any, Dict, List, Optional

from agno.models.message import Message
from agno.models.openai.responses import OpenAIResponses
from agno.models.response import ModelResponse


class _FakeError:
    def __init__(self, message: str):
        self.message = message


class _FakeOutputFunctionCall:
    def __init__(self, *, _id: str, call_id: Optional[str], name: str, arguments: str):
        self.type = "function_call"
        self.id = _id
        self.call_id = call_id
        self.name = name
        self.arguments = arguments


class _FakeResponse:
    def __init__(
        self,
        *,
        _id: str,
        output: List[Any],
        output_text: str = "",
        usage: Optional[Dict[str, Any]] = None,
        error: Optional[_FakeError] = None,
    ):
        self.id = _id
        self.output = output
        self.output_text = output_text
        self.usage = usage
        self.error = error


class _FakeStreamItem:
    def __init__(self, *, _id: str, call_id: Optional[str], name: str, arguments: str):
        self.type = "function_call"
        self.id = _id
        self.call_id = call_id
        self.name = name
        self.arguments = arguments


class _FakeStreamEvent:
    def __init__(
        self,
        *,
        type: str,
        item: Optional[_FakeStreamItem] = None,
        delta: str = "",
        response: Any = None,
        annotation: Any = None,
    ):
        self.type = type
        self.item = item
        self.delta = delta
        self.response = response
        self.annotation = annotation


def test_format_messages_maps_tool_output_fc_to_call_id():
    model = OpenAIResponses(id="gpt-4.1-mini")

    # Assistant emitted a function_call with both fc_* and call_* ids
    assistant_with_tool_call = Message(
        role="assistant",
        tool_calls=[
            {
                "id": "fc_abc123",
                "call_id": "call_def456",
                "type": "function",
                "function": {"name": "execute_shell_command", "arguments": '{"command": "ls -la"}'},
            }
        ],
    )

    # Tool output referring to the fc_* id should be normalized to call_*
    tool_output = Message(role="tool", tool_call_id="fc_abc123", content="ok")

    fm = model._format_messages(
        messages=[
            Message(role="system", content="s"),
            Message(role="user", content="u"),
            assistant_with_tool_call,
            tool_output,
        ]
    )

    # Expect one function_call and one function_call_output normalized
    fc_items = [x for x in fm if x.get("type") == "function_call"]
    out_items = [x for x in fm if x.get("type") == "function_call_output"]

    assert len(fc_items) == 1
    assert fc_items[0]["id"] == "fc_abc123"
    assert fc_items[0]["call_id"] == "call_def456"

    assert len(out_items) == 1
    assert out_items[0]["call_id"] == "call_def456"


def test_parse_provider_response_maps_ids():
    model = OpenAIResponses(id="gpt-4.1-mini")

    fake_resp = _FakeResponse(
        _id="resp_1",
        output=[_FakeOutputFunctionCall(_id="fc_abc123", call_id="call_def456", name="execute", arguments="{}")],
        output_text="",
        usage=None,
        error=None,
    )

    mr: ModelResponse = model._parse_provider_response(fake_resp)  # type: ignore[arg-type]

    assert mr.tool_calls is not None and len(mr.tool_calls) == 1
    tc = mr.tool_calls[0]
    assert tc["id"] == "fc_abc123"
    assert tc["call_id"] == "call_def456"
    assert mr.extra is not None and "tool_call_ids" in mr.extra and mr.extra["tool_call_ids"][0] == "call_def456"


def test_process_stream_response_builds_tool_calls():
    model = OpenAIResponses(id="gpt-4.1-mini")
    assistant_message = Message(role="assistant")

    # Simulate function_call added and then completed
    added = _FakeStreamEvent(
        type="response.output_item.added",
        item=_FakeStreamItem(_id="fc_abc123", call_id="call_def456", name="execute", arguments="{}"),
    )
    mr, tool_use = model._parse_provider_response_delta(added, assistant_message, {})  # type: ignore[arg-type]
    assert mr is not None
    assert mr.role is None
    assert mr.content is None
    assert mr.tool_calls == []

    # Optional: simulate args delta
    delta_ev = _FakeStreamEvent(type="response.function_call_arguments.delta", delta='{"k":1}')
    mr, tool_use = model._parse_provider_response_delta(delta_ev, assistant_message, tool_use)  # type: ignore[arg-type]
    assert mr is not None
    assert mr.role is None
    assert mr.content is None
    assert mr.tool_calls == []

    done = _FakeStreamEvent(type="response.output_item.done")
    mr, tool_use = model._parse_provider_response_delta(done, assistant_message, tool_use)  # type: ignore[arg-type]

    assert mr is not None
    assert mr.tool_calls is not None and len(mr.tool_calls) == 1
    tc = mr.tool_calls[0]
    assert tc["id"] == "fc_abc123"
    assert tc["call_id"] == "call_def456"
    assert assistant_message.tool_calls is not None and len(assistant_message.tool_calls) == 1


def test_reasoning_previous_response_skips_prior_function_call_items(monkeypatch):
    model = OpenAIResponses(id="o4-mini")  # reasoning

    # Force _using_reasoning_model to True
    monkeypatch.setattr(model, "_using_reasoning_model", lambda: True)

    assistant_with_prev = Message(role="assistant")
    assistant_with_prev.provider_data = {"response_id": "resp_123"}  # type: ignore[attr-defined]

    assistant_with_tool_call = Message(
        role="assistant",
        tool_calls=[
            {
                "id": "fc_abc123",
                "call_id": "call_def456",
                "type": "function",
                "function": {"name": "execute_shell_command", "arguments": "{}"},
            }
        ],
    )

    fm = model._format_messages(
        messages=[
            Message(role="system", content="s"),
            Message(role="user", content="u"),
            assistant_with_prev,
            assistant_with_tool_call,
        ]
    )

    # Expect no re-sent function_call when previous_response_id is present for reasoning models
    assert all(x.get("type") != "function_call" for x in fm)


def test_replayed_function_call_without_reasoning_drops_item_id_on_stored_reasoning_model():
    """With no stored response id to chain from and no reasoning item to pair with, a stored
    reasoning model must not resend the fc_* id: the API rejects it as missing its reasoning item."""
    model = OpenAIResponses(id="gpt-5")
    formatted = model._format_messages(
        messages=[
            Message(role="user", content="u"),
            Message(
                role="assistant",
                tool_calls=[
                    {
                        "id": "fc_1",
                        "call_id": "call_1",
                        "type": "function",
                        "function": {"name": "lookup", "arguments": "{}"},
                    }
                ],
            ),
            Message(role="tool", tool_call_id="fc_1", content="ok"),
        ]
    )
    function_call = next(item for item in formatted if isinstance(item, dict) and item.get("type") == "function_call")
    assert "id" not in function_call
    assert function_call["call_id"] == "call_1"
    assert formatted[-1] == {"type": "function_call_output", "call_id": "call_1", "output": "ok"}


def test_replayed_function_call_keeps_item_id_when_its_reasoning_item_is_replayed():
    """Under zero data retention the reasoning item travels with the call, and the ids bind them."""
    model = OpenAIResponses(id="gpt-5", store=False)
    formatted = model._format_messages(
        messages=[
            Message(role="user", content="u"),
            Message(
                role="assistant",
                tool_calls=[
                    {
                        "id": "fc_1",
                        "call_id": "call_1",
                        "type": "function",
                        "function": {"name": "lookup", "arguments": "{}"},
                    }
                ],
                provider_data={"reasoning_output": {"id": "rs_1", "type": "reasoning", "summary": []}},
            ),
            Message(role="tool", tool_call_id="fc_1", content="ok"),
        ]
    )
    assert getattr(formatted[1], "type", None) == "reasoning"
    assert formatted[2]["id"] == "fc_1"


def test_replayed_function_call_keeps_item_id_on_non_reasoning_model():
    model = OpenAIResponses(id="gpt-4.1-mini")
    formatted = model._format_messages(
        messages=[
            Message(role="user", content="u"),
            Message(
                role="assistant",
                tool_calls=[
                    {
                        "id": "fc_1",
                        "call_id": "call_1",
                        "type": "function",
                        "function": {"name": "lookup", "arguments": "{}"},
                    }
                ],
            ),
            Message(role="tool", tool_call_id="fc_1", content="ok"),
        ]
    )
    assert formatted[1]["id"] == "fc_1"


def test_interleaved_streaming_tool_calls_keep_separate_arguments():
    from types import SimpleNamespace

    model = OpenAIResponses(id="gpt-4.1-mini")
    assistant_message = Message(role="assistant")
    tool_use = {}

    events = [
        SimpleNamespace(
            type="response.output_item.added",
            output_index=0,
            item=SimpleNamespace(type="function_call", id="fc_A", call_id="call_A", name="echo", arguments=""),
        ),
        SimpleNamespace(
            type="response.output_item.added",
            output_index=1,
            item=SimpleNamespace(type="function_call", id="fc_B", call_id="call_B", name="echo", arguments=""),
        ),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=0, item_id="fc_A", delta='{"text": '),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=1, item_id="fc_B", delta='{"text": '),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=0, item_id="fc_A", delta='"a"}'),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=1, item_id="fc_B", delta='"bb"}'),
        SimpleNamespace(
            type="response.output_item.done",
            output_index=0,
            item=SimpleNamespace(type="function_call", id="fc_A", call_id="call_A", name="echo", arguments=""),
        ),
        SimpleNamespace(
            type="response.output_item.done",
            output_index=1,
            item=SimpleNamespace(type="function_call", id="fc_B", call_id="call_B", name="echo", arguments=""),
        ),
    ]

    for ev in events:
        _, tool_use = model._parse_provider_response_delta(ev, assistant_message, tool_use)

    assert assistant_message.tool_calls is not None
    assert len(assistant_message.tool_calls) == 2
    assert assistant_message.tool_calls[0]["call_id"] == "call_A"
    assert assistant_message.tool_calls[0]["function"]["arguments"] == '{"text": "a"}'
    assert assistant_message.tool_calls[1]["call_id"] == "call_B"
    assert assistant_message.tool_calls[1]["function"]["arguments"] == '{"text": "bb"}'


def test_non_function_output_item_done_does_not_truncate_pending_tool_call():
    from types import SimpleNamespace

    model = OpenAIResponses(id="gpt-4.1-mini")
    assistant_message = Message(role="assistant")
    tool_use = {}

    events = [
        SimpleNamespace(
            type="response.output_item.added",
            output_index=1,
            item=SimpleNamespace(type="function_call", id="fc_A", call_id="call_A", name="echo", arguments=""),
        ),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=1, item_id="fc_A", delta='{"text": '),
        SimpleNamespace(
            type="response.output_item.done",
            output_index=0,
            item=SimpleNamespace(type="message", id="msg_1"),
        ),
        SimpleNamespace(type="response.function_call_arguments.delta", output_index=1, item_id="fc_A", delta='"a"}'),
        SimpleNamespace(
            type="response.output_item.done",
            output_index=1,
            item=SimpleNamespace(type="function_call", id="fc_A", call_id="call_A", name="echo", arguments='{"text": "a"}'),
        ),
    ]

    for ev in events:
        _, tool_use = model._parse_provider_response_delta(ev, assistant_message, tool_use)

    assert assistant_message.tool_calls is not None
    assert len(assistant_message.tool_calls) == 1
    assert assistant_message.tool_calls[0]["function"]["arguments"] == '{"text": "a"}'
