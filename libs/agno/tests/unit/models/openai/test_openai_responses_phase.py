from typing import Any, Dict, List, Optional

import pytest
from openai.types.responses import Response

from agno.models.message import Message
from agno.models.openai.responses import OpenAIResponses


def _message_item(text: str, phase: Optional[str], item_id: str) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "type": "message",
        "id": item_id,
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }
    if phase is not None:
        item["phase"] = phase
    return item


def _response(output: List[Dict[str, Any]]) -> Response:
    return Response.model_validate(
        {
            "id": "resp_1",
            "object": "response",
            "created_at": 0,
            "model": "gpt-5.5",
            "status": "completed",
            "error": None,
            "usage": None,
            "output": output,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
        }
    )


def test_parse_provider_response_keeps_commentary_out_of_final_answer():
    model = OpenAIResponses(id="gpt-5.5")
    response = _response(
        [
            _message_item("Draft reply", "commentary", "msg_1"),
            _message_item("Final reply", "final_answer", "msg_2"),
        ]
    )

    model_response = model._parse_provider_response(response)

    assert model_response.content == "Final reply"
    assert model_response.provider_data is not None
    assert model_response.provider_data["phase"] == "final_answer"


def test_parse_provider_response_uses_last_final_answer():
    model = OpenAIResponses(id="gpt-5.5")
    response = _response(
        [
            _message_item("Final reply", "final_answer", "msg_1"),
            _message_item("Final reply", "final_answer", "msg_2"),
        ]
    )

    model_response = model._parse_provider_response(response)

    assert model_response.content == "Final reply"


def test_parse_provider_response_keeps_commentary_preamble_before_tool_call():
    model = OpenAIResponses(id="gpt-5.5")
    response = _response(
        [
            _message_item("Let me check that.", "commentary", "msg_1"),
            {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "lookup",
                "arguments": "{}",
                "status": "completed",
            },
        ]
    )

    model_response = model._parse_provider_response(response)

    assert model_response.content == "Let me check that."
    assert model_response.provider_data is not None
    assert model_response.provider_data["phase"] == "commentary"
    assert model_response.tool_calls is not None and len(model_response.tool_calls) == 1


def test_parse_provider_response_without_phase_is_unchanged():
    model = OpenAIResponses(id="gpt-4.1-mini")
    response = _response([_message_item("Hello", None, "msg_1")])

    model_response = model._parse_provider_response(response)

    assert model_response.content == "Hello"
    assert model_response.provider_data is not None
    assert "phase" not in model_response.provider_data


def test_format_messages_replays_assistant_phase():
    model = OpenAIResponses(id="gpt-4.1-mini")
    messages = [
        Message(role="user", content="Hi"),
        Message(role="assistant", content="Final reply", provider_data={"phase": "final_answer"}),
        Message(role="assistant", content="Older reply"),
        Message(role="user", content="Thanks"),
    ]

    formatted = model._format_messages(messages)

    assert formatted[1] == {"role": "assistant", "content": "Final reply", "phase": "final_answer"}
    assert formatted[2] == {"role": "assistant", "content": "Older reply"}


@pytest.mark.parametrize("model_id", ["gpt-4.1-mini", "gpt-5.5"])
def test_commentary_before_a_tool_call_round_trips(model_id):
    model = OpenAIResponses(id=model_id, store=False)
    function_call = {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "call_1",
        "name": "lookup",
        "arguments": "{}",
        "status": "completed",
    }
    reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "encrypted"}
    parsed = model._parse_provider_response(
        _response([reasoning, _message_item("Checking", "commentary", "msg_1"), function_call])
    )
    messages = [
        Message(role="user", content="Hi"),
        Message(
            role="assistant", content=parsed.content, tool_calls=parsed.tool_calls, provider_data=parsed.provider_data
        ),
        Message(role="tool", tool_call_id="call_1", content="Result"),
    ]

    formatted = model._format_messages(messages)

    replayed = [item for item in formatted if isinstance(item, dict)]
    assert replayed[1:] == [
        {"role": "assistant", "content": "Checking", "phase": "commentary"},
        function_call,
        {"type": "function_call_output", "call_id": "call_1", "output": "Result"},
    ]
    # The reasoning item stays ahead of the message and the call it produced.
    if len(formatted) > len(replayed):
        assert formatted[1].type == "reasoning"


def test_a_tool_call_without_a_phase_is_replayed_without_its_text():
    model = OpenAIResponses(id="gpt-4.1-mini")
    tool_call = {"id": "fc_1", "call_id": "call_1", "type": "function", "function": {"name": "a", "arguments": "{}"}}

    formatted = model._format_messages([Message(role="assistant", content="Checking", tool_calls=[tool_call])])

    assert [item["type"] for item in formatted] == ["function_call"]


def test_chained_tool_call_does_not_resend_commentary():
    model = OpenAIResponses(id="gpt-5.5")
    tool_call = {"id": "fc_1", "call_id": "call_1", "type": "function", "function": {"name": "a", "arguments": "{}"}}
    provider_data = {"response_id": "resp_1", "phase": "commentary"}
    messages = [
        Message(role="user", content="Hi"),
        Message(role="assistant", content="Checking", tool_calls=[tool_call], provider_data=provider_data),
        Message(role="tool", tool_call_id="call_1", content="Result"),
    ]

    assert model._format_messages(messages) == [
        {"type": "function_call_output", "call_id": "call_1", "output": "Result"}
    ]


def test_a_refusal_does_not_label_the_commentary_as_the_final_answer():
    model = OpenAIResponses(id="gpt-5.5")
    refusal = _message_item("", "final_answer", "msg_2")
    refusal["content"] = [{"type": "refusal", "refusal": "I can't help with that."}]

    model_response = model._parse_provider_response(
        _response([_message_item("Draft reply", "commentary", "msg_1"), refusal])
    )

    assert model_response.content == "Draft reply"
    assert model_response.provider_data is not None
    assert model_response.provider_data["phase"] == "commentary"
