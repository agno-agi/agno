import importlib.util
import math
import os
import sys
from enum import Enum
from typing import List, Literal, Optional

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx2
from microsoft_teams.cards import AdaptiveCard, RichTextBlock, TextRun

from agno.models.response import ToolExecution
from agno.os.interfaces.msteams import helpers
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.tools.function import UserFeedbackOption, UserFeedbackQuestion, UserInputField

from .test_msteams_helpers import _make_config, debug_logs, teams_http

_BOT = {"id": "28:bot", "name": "Bot"}


class _Color(Enum):
    RED = "red"
    BLUE = "blue"


def _requirement(tool_name: Optional[str] = "delete_file", **tool) -> RunRequirement:
    return RunRequirement(tool_execution=ToolExecution(tool_name=tool_name, **tool))


def _paused(*requirements: RunRequirement) -> RunOutput:
    return RunOutput(run_id="run-1", session_id="session-1", status=RunStatus.paused, requirements=list(requirements))


def _card() -> AdaptiveCard:
    return AdaptiveCard(body=[RichTextBlock(inlines=[TextRun(text="Approve delete_file?")])])


@pytest.mark.asyncio
async def test_a_card_is_posted_as_one_adaptive_card_reply_from_the_bot():
    card = _card()
    with teams_http() as http:
        await helpers.send_card_async(
            "https://svc", "conv-1", card, _make_config(), reply_to_activity_id="incoming", bot_identity=_BOT
        )
    assert [(r.method, str(r.url)) for r in http.requests] == [
        ("POST", "https://svc/v3/conversations/conv-1/activities")
    ]
    (body,) = http.bodies
    assert (body["type"], body["replyToId"], body["from"]) == ("message", "incoming", _BOT)
    assert body["attachments"] == [
        {
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": card.model_dump(by_alias=True, exclude_none=True),
        }
    ]
    # The caller shows the plain notice instead, so a failed post is raised
    with teams_http(400) as http, pytest.raises(httpx2.HTTPStatusError):
        await helpers.send_card_async("https://svc", "conv-1", card, _make_config(), bot_identity=_BOT)


@pytest.mark.asyncio
async def test_a_card_is_edited_in_place_as_the_stream_edits_a_message():
    card = _card()
    with teams_http(200) as http:
        await helpers.edit_card_async("https://svc", "conv-1", "card-1", card, _make_config(), bot_identity=_BOT)
    assert [(r.method, str(r.url)) for r in http.requests] == [
        ("PUT", "https://svc/v3/conversations/conv-1/activities/card-1")
    ]
    (body,) = http.bodies
    assert (body["type"], body["id"], body["from"], body["conversation"]) == (
        "message",
        "card-1",
        _BOT,
        {"id": "conv-1"},
    )
    assert body["attachments"] == [
        {
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": card.model_dump(by_alias=True, exclude_none=True),
        }
    ]


@pytest.mark.asyncio
# An empty 200 answer has no `id`, which the SDK reads with a KeyError
@pytest.mark.parametrize(
    "answer,reason",
    [(500, "HTTPStatusError: PUT status=500"), (httpx2.Response(200), "KeyError at activity.py")],
    ids=["server-error", "empty-200"],
)
async def test_a_failed_card_edit_is_logged_and_not_raised(answer, reason, caplog):
    with debug_logs(caplog), teams_http(answer) as http:
        await helpers.edit_card_async("https://svc", "conv-1", "card-1", _card(), _make_config(), bot_identity=_BOT)
    assert len(http.requests) == 1
    assert f"MSTeams: card edit failed (non-fatal): {reason}" in caplog.text
    for private in ("conv-1", "card-1", "https://svc", "Approve delete_file"):
        assert private not in caplog.text


def test_missing_teams_cards_package_explains_the_install(monkeypatch):
    monkeypatch.setitem(sys.modules, "microsoft_teams.cards", None)
    spec = importlib.util.spec_from_file_location("msteams_helpers_without_cards", helpers.__file__)
    with pytest.raises(ImportError, match=r"pip install 'agno\[msteams\]'"):
        spec.loader.exec_module(importlib.util.module_from_spec(spec))


def test_waiting_lines_name_each_active_requirement_in_slacks_words():
    from agno.os.interfaces.msteams.hitl import waiting_lines

    run = _paused(
        _requirement("delete_file", requires_confirmation=True),
        _requirement("send_email", requires_user_input=True, user_input_schema=[UserInputField("to", str)]),
        _requirement(None, external_execution_required=True),
        _requirement(
            "ask_user",
            requires_user_input=True,
            user_feedback_schema=[UserFeedbackQuestion(question="Pick", options=[UserFeedbackOption(label="a")])],
        ),
        # Already answered, so not waiting
        _requirement("archive", requires_confirmation=True, confirmed=True),
    )
    lines = waiting_lines(run)
    assert lines == [
        "Awaiting approval of delete_file",
        "Awaiting input for send_email",
        "Awaiting output for tool",
        "Awaiting feedback",
    ]
    # Sent as one message, so Teams keeps the lines apart only with a blank line between them
    assert "\n\n".join(lines) == (
        "Awaiting approval of delete_file\n\nAwaiting input for send_email\n\nAwaiting output for tool\n\nAwaiting feedback"
    )


def test_model_text_is_one_inert_text_run_capped_at_the_display_limit():
    from agno.os.interfaces.msteams.hitl import _MAX_DISPLAY_CHARS, _inert

    assert _MAX_DISPLAY_CHARS == 1_000
    link = "[open](https://evil.example) **now**"
    assert _inert(link).model_dump(by_alias=True, exclude_none=True) == {
        "type": "RichTextBlock",
        "inlines": [{"type": "TextRun", "text": link}],
    }
    assert _inert("x" * 1_500).inlines[0].text == "x" * 1_000
    assert _inert(None).inlines[0].text == ""


@pytest.mark.parametrize(
    "value,expected",
    [
        (True, "true"),
        (False, "false"),
        ([1, "two"], '[1, "two"]'),
        ({"a": 1}, '{"a": 1}'),
        (_Color.RED, "red"),
        (3, "3"),
        ("text", "text"),
        (None, None),
    ],
)
def test_prefills_are_the_text_a_card_input_accepts(value, expected):
    from agno.os.interfaces.msteams.hitl import _prefill

    assert _prefill(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [(["café", "東京"], '["café", "東京"]'), ({"city": "Zürich"}, '{"city": "Zürich"}')],
    ids=["list", "dict"],
)
def test_a_json_prefill_keeps_non_ascii_text_and_parses_back(value, expected):
    from pydantic import TypeAdapter

    from agno.os.interfaces.msteams.hitl import _prefill

    # The person edits this text, so it shows the characters, never \u escapes
    assert _prefill(value) == expected
    # The parse an answer to a list or dict field goes through
    assert TypeAdapter(type(value)).validate_json(expected) == value


@pytest.mark.parametrize(
    "value,expected", [(3, 3.0), ("2.5", 2.5), (math.nan, None), (math.inf, None), ("five", None), (None, None)]
)
def test_a_number_prefill_is_finite_or_left_out(value, expected):
    from agno.os.interfaces.msteams.hitl import _number_prefill

    assert _number_prefill(value) == expected


def test_field_types_keep_dropdowns_and_read_other_types_as_they_reload():
    from agno.os.interfaces.msteams.hitl import _field_type

    def reloaded(field: UserInputField) -> UserInputField:
        return UserInputField.from_dict(field.to_dict())

    assert _field_type(UserInputField("mode", Literal["a", "b"])) == Literal["a", "b"]
    assert _field_type(UserInputField("color", _Color)) is _Color
    assert _field_type(UserInputField("count", Optional[int])) is int
    assert _field_type(UserInputField("tags", list)) is list
    # A typed list is text in a live run as after a reload, where its stored name is unknown
    ids = UserInputField("ids", List[int])
    assert _field_type(ids) is str
    assert _field_type(reloaded(ids)) is str


def _dump(card) -> dict:
    # The dict the SDK posts; the card's own attributes keep SDK types such as SubmitActionData
    return card.model_dump(by_alias=True, exclude_none=True)


def _elements(node) -> list:
    """Every element of a dumped card, depth first."""
    found = []
    if isinstance(node, dict):
        if "type" in node:
            found.append(node)
        for child in node.values():
            found.extend(_elements(child))
    elif isinstance(node, list):
        for child in node:
            found.extend(_elements(child))
    return found


def _inputs(card) -> dict:
    return {e["id"]: e for e in _elements(_dump(card)["body"]) if e["type"].startswith("Input.")}


def _texts(card) -> list:
    return [e["text"] for e in _elements(_dump(card)["body"]) if e["type"] == "TextRun"]


def _text_block(text: str) -> dict:
    return {"type": "RichTextBlock", "inlines": [{"type": "TextRun", "text": text}]}


def test_a_confirmation_row_asks_approve_or_reject_with_a_hidden_reason():
    from agno.os.interfaces.msteams.hitl import pause_card

    req = _requirement("delete_file", tool_args={"path": "[x](https://evil.example)"}, requires_confirmation=True)
    body = _dump(pause_card(_paused(req), "session-1"))["body"]
    rid = req.id
    # The model's arguments are a TextRun, never markdown a link could hide in
    assert body == [
        _text_block('delete_file(path="[x](https://evil.example)")'),
        {
            "type": "Input.ChoiceSet",
            "id": f"{rid}.decision",
            "style": "expanded",
            "isRequired": True,
            "choices": [{"title": "Approve", "value": "approve"}, {"title": "Reject", "value": "reject"}],
        },
        {
            "type": "ActionSet",
            "actions": [
                {"type": "Action.ToggleVisibility", "title": "Add a reason", "targetElements": [f"{rid}.reason"]}
            ],
        },
        {"type": "Input.Text", "id": f"{rid}.reason", "isMultiline": True, "isVisible": False},
    ]


def test_user_input_fields_get_one_labelled_input_each_by_type():
    from agno.os.interfaces.msteams.hitl import pause_card

    fields = [
        UserInputField("to", str, description="Who gets it", value="a@example.com"),
        UserInputField("count", int, value=3),
        UserInputField("urgent", bool, value=True),
        UserInputField("color", _Color, value=_Color.BLUE),
        UserInputField("mode", Literal["fast", "slow"], value="slow"),
        UserInputField("tags", list, value=["a"]),
        UserInputField("meta", dict, value={"k": 1}),
        UserInputField("ids", List[int], value=[1, 2]),
        # A parameter with a default: the box is still required, as Slack's is
        UserInputField("cc", str, required=False),
    ]
    req = _requirement("send_email", requires_user_input=True, user_input_schema=fields)
    card = pause_card(_paused(req), "session-1")
    inputs = _inputs(card)
    field = {name: inputs[f"{req.id}.field.{name}"] for name in [f.name for f in fields]}
    assert field["to"] == {
        "type": "Input.Text",
        "id": f"{req.id}.field.to",
        "label": "to",
        "isRequired": True,
        "value": "a@example.com",
        "isMultiline": False,
    }
    assert "Who gets it" in _texts(card)
    assert (field["count"]["type"], field["count"]["value"], field["count"]["isRequired"]) == (
        "Input.Number",
        3.0,
        True,
    )
    # A required toggle only passes when switched on, so it is never marked required
    assert field["urgent"] == {
        "type": "Input.Toggle",
        "id": f"{req.id}.field.urgent",
        "label": "urgent",
        "title": "urgent",
        "value": "true",
        "valueOn": "true",
        "valueOff": "false",
    }
    assert field["color"]["type"] == "Input.ChoiceSet"
    assert field["color"]["choices"] == [{"title": "red", "value": "red"}, {"title": "blue", "value": "blue"}]
    assert field["color"]["value"] == "blue"
    assert field["mode"]["choices"] == [{"title": "fast", "value": "fast"}, {"title": "slow", "value": "slow"}]
    assert field["mode"]["value"] == "slow"
    assert (field["tags"]["isMultiline"], field["tags"]["value"]) == (True, '["a"]')
    assert (field["meta"]["isMultiline"], field["meta"]["value"]) == (True, '{"k": 1}')
    # A typed list is one line of text, as it reads after a reload
    assert (field["ids"]["type"], field["ids"]["isMultiline"], field["ids"]["value"]) == ("Input.Text", False, "[1, 2]")
    assert "value" not in field["cc"]
    for name, element in field.items():
        assert element["label"] == name
        assert element.get("isRequired") is (None if name == "urgent" else True)


def test_an_external_tool_asks_for_its_result():
    from agno.os.interfaces.msteams.hitl import pause_card

    req = _requirement("run_query", external_execution_required=True)
    assert _inputs(pause_card(_paused(req), "session-1")) == {
        f"{req.id}.result": {
            "type": "Input.Text",
            "id": f"{req.id}.result",
            "label": "Result",
            "isMultiline": True,
            "isRequired": True,
        }
    }


def test_feedback_options_are_sent_by_position_and_a_question_without_options_is_text():
    from agno.os.interfaces.msteams.hitl import pause_card

    req = _requirement(
        "ask_user",
        requires_user_input=True,
        user_feedback_schema=[
            UserFeedbackQuestion(
                question="Which sizes?",
                multi_select=True,
                options=[UserFeedbackOption(label="Small, cheap"), UserFeedbackOption(label="Large")],
            ),
            UserFeedbackQuestion(question="Which one?", options=[UserFeedbackOption(label="A")]),
            UserFeedbackQuestion(question="Anything else to add?"),
        ],
    )
    card = pause_card(_paused(req), "session-1")
    inputs = _inputs(card)
    # A label with a comma stays whole, because the answer is its index
    assert inputs[f"{req.id}.feedback.0"] == {
        "type": "Input.ChoiceSet",
        "id": f"{req.id}.feedback.0",
        "isRequired": True,
        "isMultiSelect": True,
        "choices": [{"title": "Small, cheap", "value": "0"}, {"title": "Large", "value": "1"}],
    }
    assert inputs[f"{req.id}.feedback.1"]["isMultiSelect"] is False
    assert f"{req.id}.feedback.2" not in inputs
    assert {"Which sizes?", "Which one?", "Anything else to add?"} <= set(_texts(card))


def test_a_mixed_pause_is_one_card_with_one_submit():
    from agno.os.interfaces.msteams.hitl import pause_card

    confirm = _requirement("delete_file", requires_confirmation=True)
    external = _requirement("run_query", external_execution_required=True)
    card = _dump(pause_card(_paused(confirm, external), "session-1"))
    assert (card["type"], card["version"]) == ("AdaptiveCard", "1.5")
    assert card["actions"] == [
        {
            "type": "Action.Execute",
            "title": "Submit",
            "verb": "submit",
            "associatedInputs": "auto",
            "data": {
                "agno_hitl": 1,
                "run_id": "run-1",
                "session_id": "session-1",
                "requirement_ids": [confirm.id, external.id],
            },
        }
    ]
    assert not [e for e in _elements(card["body"]) if e["type"] == "Action.Execute"]


@pytest.mark.parametrize(
    "requirements",
    [
        [_requirement(requires_confirmation=True, approval_type="required")],
        [_requirement(requires_confirmation=True, approval_type="audit")],
        [_requirement("book_table", requires_user_input=True, pause_source="mcp_elicitation")],
        [_requirement(requires_confirmation=True, resume_state={"step": 1})],
        [_requirement(requires_confirmation=True), _requirement("open_link", requires_url_action=True)],
        [_requirement("send_email", requires_user_input=True, user_input_schema=[])],
        [_requirement(requires_confirmation=True, confirmed=True)],
        [],
        # Teams counts a message in UTF-16, where each of these takes 4 bytes
        [
            _requirement(
                "send_email",
                requires_user_input=True,
                user_input_schema=[UserInputField("body", str, value="\U0001f600" * 20_001)],
            )
        ],
    ],
    ids=[
        "approval-required",
        "approval-audit",
        "mid-call-question",
        "resume-state",
        "url-action",
        "empty-form",
        "nothing-active",
        "no-requirements",
        "too-large",
    ],
)
def test_pauses_a_card_cannot_answer_keep_the_notice(requirements):
    from agno.os.interfaces.msteams.hitl import pause_card

    assert pause_card(_paused(*requirements), "session-1") is None


def test_a_card_is_measured_as_the_bytes_teams_receives():
    import json

    from agno.os.interfaces.msteams.formatting import MESSAGE_LIMIT_BYTES
    from agno.os.interfaces.msteams.hitl import pause_card

    text = "é東" * 10_000
    form = _requirement(
        "send_email", requires_user_input=True, user_input_schema=[UserInputField("body", str, value=text)]
    )
    card = pause_card(_paused(form), "session-1")
    assert card is not None
    # The card is posted unescaped; escaped, each of these characters would count 12 UTF-16 bytes instead of 2
    posted = json.dumps(_dump(card), ensure_ascii=False, separators=(",", ":"))
    assert len(posted.encode("utf-16-le")) < MESSAGE_LIMIT_BYTES < len(json.dumps(_dump(card)).encode("utf-16-le"))
    assert _inputs(card)[f"{form.id}.field.body"]["value"] == text


def test_display_text_is_capped_but_an_input_value_is_not():
    from agno.os.interfaces.msteams.hitl import pause_card

    long = "y" * 1_500
    form = _requirement(
        "send_email",
        requires_user_input=True,
        user_input_schema=[UserInputField("body", str, description=long, value=long)],
    )
    question = _requirement(
        "ask_user",
        requires_user_input=True,
        user_feedback_schema=[UserFeedbackQuestion(question=long, options=[UserFeedbackOption(label=long)])],
    )
    card = pause_card(_paused(form, question), "session-1")
    assert _texts(card) == ["send_email()", "y" * 1_000, "ask_user()", "y" * 1_000]
    inputs = _inputs(card)
    assert inputs[f"{form.id}.field.body"]["value"] == long
    assert inputs[f"{question.id}.feedback.0"]["choices"] == [{"title": "y" * 1_000, "value": "0"}]


def test_the_answered_card_shows_who_answered_and_what_without_reasons():
    from agno.os.interfaces.msteams.hitl import Answers, result_card

    approve = _requirement("delete_file", tool_args={"path": "/tmp/x"}, requires_confirmation=True)
    reject = _requirement("archive", tool_args={"id": 7}, requires_confirmation=True)
    form = _requirement("send_email", requires_user_input=True, user_input_schema=[UserInputField("count", int)])
    external = _requirement("run_query", external_execution_required=True)
    question = _requirement(
        "ask_user",
        requires_user_input=True,
        user_feedback_schema=[UserFeedbackQuestion(question="Size?", options=[UserFeedbackOption(label="Large")])],
    )
    answers = Answers(
        decisions={approve.id: True, reject.id: False},
        reasons={reject.id: "secret reason"},
        inputs={form.id: {"count": 3}},
        results={external.id: "rows: 3"},
        picks={question.id: {"Size?": ["Large"]}},
    )
    card = result_card([approve, reject, form, external, question], answers, "Priya")
    assert _dump(card) == {
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [
            _text_block("Answered by Priya"),
            _text_block('Approved: delete_file(path="/tmp/x")'),
            _text_block("Rejected: archive(id=7)"),
            _text_block("Submitted: send_email(count=3)"),
            _text_block('Submitted: run_query(result="rows: 3")'),
            _text_block('Submitted: ask_user(Size?=["Large"])'),
        ],
    }
    assert _texts(result_card([approve], answers, None)) == ["Answered", 'Approved: delete_file(path="/tmp/x")']


def test_a_note_card_is_one_line():
    from agno.os.interfaces.msteams.hitl import note_card

    assert _dump(note_card("This request is no longer waiting.")) == {
        "type": "AdaptiveCard",
        "version": "1.5",
        "body": [_text_block("This request is no longer waiting.")],
    }
