import asyncio
import importlib.util
import json
import math
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from datetime import date
from enum import Enum
from types import SimpleNamespace
from typing import Any, List, Literal, Optional
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient
from microsoft_teams.cards import AdaptiveCard, RichTextBlock, TextRun

from agno.agent import Agent, RemoteAgent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.exceptions import RunNotFoundError
from agno.models.base import Model
from agno.models.response import ModelResponse, ToolExecution
from agno.os.interfaces.msteams import MSTeams, helpers
from agno.os.interfaces.msteams import router as router_module
from agno.os.interfaces.msteams.stream import MSTeamsStream
from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput, ToolCallStartedEvent
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.team import Team
from agno.tools import tool
from agno.tools.function import UserFeedbackOption, UserFeedbackQuestion, UserInputField
from agno.workflow import Step, Workflow

from .test_msteams_helpers import _make_config, debug_logs, teams_credentials, teams_http
from .test_msteams_helpers import streaming as streaming_http
from .test_msteams_router import (
    _ACCOUNT,
    _APPROVAL,
    _ERROR,
    _TYPING,
    _activity,
    _checked,
    _entity,
    _held_until,
    _posts,
    _roster,
    _run_streamed,
    _teams_activity,
    _until,
    _webhook,
)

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
    # Cut as Slack cuts display text: the limit holds the "…" that shows something was cut
    assert _inert("x" * 1_500).inlines[0].text == "x" * 999 + "…"
    assert _inert("x" * 1_000).inlines[0].text == "x" * 1_000
    assert _inert(None).inlines[0].text == ""


@pytest.mark.parametrize(
    "value,expected",
    [
        (True, "true"),
        (False, "false"),
        ([1, "two"], '[1, "two"]'),
        ({"a": 1}, '{"a": 1}'),
        # A value plain JSON can't hold is shown as its text, as in Slack
        ([date(2026, 1, 2)], '["2026-01-02"]'),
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
    "value,expected", [(3, "3"), ("2.5", "2.5"), (math.nan, None), (math.inf, None), ("five", None), (None, None)]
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
        UserInputField("ratio", float, value=math.nan),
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
    # A number is a one-line text box, as in Slack, so the answer arrives exactly as typed and is checked on Submit
    assert field["count"] == {
        "type": "Input.Text",
        "id": f"{req.id}.field.count",
        "label": "count",
        "isRequired": True,
        "value": "3",
        "isMultiline": False,
    }
    # A prefill that is not a finite number leaves the box empty
    assert (field["ratio"]["type"], "value" in field["ratio"]) == ("Input.Text", False)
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
    cut = "y" * 999 + "…"
    assert _texts(card) == ["send_email()", cut, "ask_user()", cut]
    inputs = _inputs(card)
    assert inputs[f"{form.id}.field.body"]["value"] == long
    assert inputs[f"{question.id}.feedback.0"]["choices"] == [{"title": cut, "value": "0"}]


def test_a_long_dropdown_choice_is_cut_in_its_title_but_sent_whole():
    from agno.os.interfaces.msteams.hitl import pause_card

    long = "z" * 1_500
    form = _requirement(
        "send_email",
        requires_user_input=True,
        user_input_schema=[UserInputField("mode", Literal[long, "short"])],  # type: ignore[valid-type]
    )
    choices = _inputs(pause_card(_paused(form), "session-1"))[f"{form.id}.field.mode"]["choices"]
    assert choices == [{"title": "z" * 999 + "…", "value": long}, {"title": "short", "value": "short"}]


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


class _Level(Enum):
    LOW = 1
    HIGH = 2


def _submit(**data) -> dict:
    return {
        "type": "invoke",
        "name": "adaptiveCard/action",
        "replyToId": "card-1",
        "value": {
            "trigger": "manual",
            "action": {
                "type": "Action.Execute",
                "verb": "submit",
                "data": {
                    "agno_hitl": 1,
                    "run_id": "run-1",
                    "session_id": "session-1",
                    "requirement_ids": ["r1"],
                    **data,
                },
            },
        },
    }


def _without(path: str):
    def change(activity: dict) -> None:
        *parents, key = path.split(".")
        node = activity
        for parent in parents:
            node = node[parent]
        del node[key]

    return change


def _set(path: str, value):
    def change(activity: dict) -> None:
        *parents, key = path.split(".")
        node = activity
        for parent in parents:
            node = node[parent]
        node[key] = value

    return change


def test_a_submit_of_an_agno_card_gives_its_ids_and_values():
    from agno.os.interfaces.msteams.hitl import SubmitData, parse_submit

    expected = SubmitData(
        run_id="run-1",
        session_id="session-1",
        requirement_ids=["r1"],
        card_id="card-1",
        values={"r1.decision": "approve", "r1.reason": ""},
    )
    activity = _submit(**{"r1.decision": "approve", "r1.reason": ""})
    assert parse_submit(activity) == expected
    _without("value.trigger")(activity)
    assert parse_submit(activity) == expected


@pytest.mark.parametrize(
    "change",
    [
        _set("type", "message"),
        _set("name", "adaptiveCard/fetch"),
        _set("value.trigger", "automatic"),
        _set("value.action.verb", "refresh"),
        _without("value.action.data.agno_hitl"),
        _set("value.action.data.agno_hitl", 2),
        _set("value.action.data.run_id", 7),
        _set("value.action.data.session_id", None),
        _set("value.action.data.requirement_ids", "r1"),
        _set("value.action.data.requirement_ids", ["r1", 2]),
        _without("replyToId"),
        _set("replyToId", ""),
        _set("value", "x"),
        _set("value.action", None),
    ],
    ids=[
        "not-invoke",
        "other-invoke",
        "automatic",
        "other-verb",
        "no-marker",
        "other-marker",
        "run-id-not-text",
        "no-session-id",
        "ids-not-list",
        "id-not-text",
        "no-reply-to",
        "empty-reply-to",
        "value-not-dict",
        "no-action",
    ],
)
def test_anything_but_a_manual_agno_submit_is_not_parsed(change):
    from agno.os.interfaces.msteams.hitl import parse_submit

    activity = _submit()
    change(activity)
    assert parse_submit(activity) is None


def _form(*fields: UserInputField) -> RunRequirement:
    return _requirement("send_email", requires_user_input=True, user_input_schema=list(fields))


def _sizes() -> RunRequirement:
    return _requirement(
        "ask_user",
        requires_user_input=True,
        user_feedback_schema=[
            UserFeedbackQuestion(
                question="Which sizes?",
                multi_select=True,
                options=[
                    UserFeedbackOption(label="Small, cheap"),
                    UserFeedbackOption(label="Medium"),
                    UserFeedbackOption(label="Large"),
                ],
            ),
            UserFeedbackQuestion(question="Anything else to add?"),
        ],
    )


@pytest.mark.parametrize("blank", ["missing", "", "   "])
def test_a_missing_or_blank_value_is_a_problem_for_every_field(blank):
    from agno.os.interfaces.msteams.hitl import collect_answers

    confirm = _requirement("delete_file", requires_confirmation=True)
    form = _form(
        UserInputField("to", str),
        UserInputField("count", int),
        UserInputField("urgent", bool),
        UserInputField("tags", list),
    )
    external = _requirement("run_query", external_execution_required=True)
    feedback = _sizes()
    ids = [
        f"{confirm.id}.decision",
        f"{form.id}.field.to",
        f"{form.id}.field.count",
        f"{form.id}.field.urgent",
        f"{form.id}.field.tags",
        f"{external.id}.result",
        f"{feedback.id}.feedback.0",
    ]
    values = {} if blank == "missing" else dict.fromkeys(ids, blank)
    answers, problems = collect_answers([confirm, form, external, feedback], values)
    assert answers is None
    # Slack's texts: the tool, field or question, then what is missing
    assert problems == [
        "delete_file: Approval decision required",
        "to: This field is required",
        "count: This field is required",
        "urgent: This field is required",
        "tags: This field is required",
        "result: Result must be non-empty",
        "Which sizes?: No option selected",
    ]


def test_answers_convert_to_each_field_type():
    from agno.os.interfaces.msteams.hitl import collect_answers

    form = _form(
        UserInputField("to", str),
        UserInputField("count", int),
        UserInputField("total", int),
        UserInputField("whole", int),
        UserInputField("ratio", float),
        UserInputField("urgent", bool),
        UserInputField("quiet", bool),
        UserInputField("tags", list),
        UserInputField("meta", dict),
        UserInputField("mode", Literal["fast", "slow"]),
        UserInputField("level", _Level),
        # A live typed list, as a cached session keeps it: text, as after a reload
        UserInputField("ids", List[int]),
    )
    raw = {
        "to": " a@example.com ",
        "count": "3",
        "total": 3,
        # A number box may send a whole number with a zero fraction
        "whole": "3.0",
        "ratio": "2.5",
        "urgent": "true",
        "quiet": "false",
        "tags": '["a", "b"]',
        "meta": '{"k": 1}',
        "mode": "slow",
        "level": "1",
        "ids": "[1, 2]",
    }
    answers, problems = collect_answers([form], {f"{form.id}.field.{k}": v for k, v in raw.items()})
    assert problems == []
    assert answers.inputs == {
        form.id: {
            "to": " a@example.com ",
            "count": 3,
            "total": 3,
            "whole": 3,
            "ratio": 2.5,
            "urgent": True,
            "quiet": False,
            "tags": ["a", "b"],
            "meta": {"k": 1},
            "mode": "slow",
            # A number-valued choice reaches the tool as text, as in Slack
            "level": "1",
            "ids": "[1, 2]",
        }
    }


@pytest.mark.parametrize(
    "field,value,problem",
    [
        (UserInputField("count", int), "nan", "count: Must be a whole number"),
        (UserInputField("count", int), "3.5", "count: Must be a whole number"),
        (UserInputField("ratio", float), "nan", "ratio: Must be a number"),
        (UserInputField("ratio", float), math.inf, "ratio: Must be a number"),
        (UserInputField("ratio", float), "five", "ratio: Must be a number"),
        (UserInputField("urgent", bool), "yes", "urgent: Must be true or false"),
        (UserInputField("tags", list), "[1, 2", "tags: Must be a JSON list"),
        (UserInputField("tags", list), '{"a": 1}', "tags: Must be a JSON list"),
        (UserInputField("meta", dict), "[]", "meta: Must be a JSON object"),
        (UserInputField("to", str), 5, "to: Must be text"),
    ],
    ids=[
        "int-nan",
        "int-fraction",
        "float-nan",
        "float-inf",
        "float-word",
        "bool",
        "bad-json",
        "list-object",
        "dict-list",
        "text",
    ],
)
def test_a_value_that_does_not_convert_is_a_problem_naming_the_field(field, value, problem):
    from agno.os.interfaces.msteams.hitl import collect_answers

    form = _form(field)
    answers, problems = collect_answers([form], {f"{form.id}.field.{field.name}": value})
    assert (answers, problems) == (None, [problem])


@pytest.mark.parametrize("picked", [["0", "2"], "0,2"], ids=["list", "comma-text"])
def test_feedback_picks_map_back_to_their_labels_by_question(picked):
    from agno.os.interfaces.msteams.hitl import collect_answers

    feedback = _sizes()
    answers, problems = collect_answers([feedback], {f"{feedback.id}.feedback.0": picked})
    assert problems == []
    # A question without options is answered with no picks
    assert answers.picks == {feedback.id: {"Which sizes?": ["Small, cheap", "Large"], "Anything else to add?": []}}


@pytest.mark.parametrize("picked", ["3", "-1", "one", ["0", None]])
def test_a_feedback_pick_that_is_not_an_option_is_a_problem(picked):
    from agno.os.interfaces.msteams.hitl import collect_answers

    feedback = _sizes()
    answers, problems = collect_answers([feedback], {f"{feedback.id}.feedback.0": picked})
    assert (answers, problems) == (None, ["Which sizes?: No option selected"])


def test_a_reason_is_kept_only_on_reject():
    from agno.os.interfaces.msteams.hitl import collect_answers

    approved = _requirement("delete_file", requires_confirmation=True)
    rejected = _requirement("archive", requires_confirmation=True)
    no_reason = _requirement("move", requires_confirmation=True)
    answers, problems = collect_answers(
        [approved, rejected, no_reason],
        {
            f"{approved.id}.decision": "approve",
            f"{approved.id}.reason": "not used",
            f"{rejected.id}.decision": "reject",
            f"{rejected.id}.reason": "Wrong folder",
            f"{no_reason.id}.decision": "reject",
            f"{no_reason.id}.reason": "  ",
        },
    )
    assert problems == []
    assert answers.decisions == {approved.id: True, rejected.id: False, no_reason.id: False}
    assert answers.reasons == {rejected.id: "Wrong folder"}


def test_an_unknown_decision_is_a_problem():
    from agno.os.interfaces.msteams.hitl import collect_answers

    confirm = _requirement("delete_file", requires_confirmation=True)
    assert collect_answers([confirm], {f"{confirm.id}.decision": "maybe"}) == (
        None,
        ["delete_file: Approval decision required"],
    )


def _spy(requirement: RunRequirement, method: str):
    return patch.object(requirement, method, wraps=getattr(requirement, method))


def test_an_approval_confirms_and_a_rejection_rejects_with_its_reason():
    from agno.os.interfaces.msteams.hitl import Answers, apply_answers

    approved = _requirement("delete_file", requires_confirmation=True)
    rejected = _requirement("archive", requires_confirmation=True)
    no_reason = _requirement("move", requires_confirmation=True)
    answers = Answers(
        decisions={approved.id: True, rejected.id: False, no_reason.id: False}, reasons={rejected.id: "Wrong folder"}
    )
    with _spy(approved, "confirm") as confirm, _spy(rejected, "reject") as reject, _spy(no_reason, "reject") as plain:
        apply_answers([approved, rejected, no_reason], answers)
    confirm.assert_called_once_with()
    reject.assert_called_once_with("Wrong folder")
    plain.assert_called_once_with(None)
    assert (approved.tool_execution.confirmed, rejected.tool_execution.confirmed) == (True, False)
    assert rejected.tool_execution.confirmation_note == "Wrong folder"
    assert all(r.is_resolved() for r in (approved, rejected, no_reason))


def test_inputs_are_provided_by_field_name():
    from agno.os.interfaces.msteams.hitl import Answers, apply_answers

    form = _form(UserInputField("to", str), UserInputField("count", int))
    with _spy(form, "provide_user_input") as provide:
        apply_answers([form], Answers(inputs={form.id: {"to": "a@example.com", "count": 3}}))
    provide.assert_called_once_with({"to": "a@example.com", "count": 3})
    assert [(f.name, f.value) for f in form.tool_execution.user_input_schema] == [("to", "a@example.com"), ("count", 3)]
    assert form.is_resolved()


def test_an_external_result_is_set():
    from agno.os.interfaces.msteams.hitl import Answers, apply_answers

    external = _requirement("run_query", external_execution_required=True)
    with _spy(external, "set_external_execution_result") as set_result:
        apply_answers([external], Answers(results={external.id: "rows: 3"}))
    set_result.assert_called_once_with("rows: 3")
    assert external.tool_execution.result == "rows: 3"
    assert external.is_resolved()


def test_an_ask_user_row_is_answered_as_feedback():
    from agno.os.interfaces.msteams.hitl import Answers, apply_answers

    feedback = _sizes()
    picks = {"Which sizes?": ["Medium"], "Anything else to add?": []}
    with _spy(feedback, "provide_user_feedback") as provide, _spy(feedback, "provide_user_input") as user_input:
        apply_answers([feedback], Answers(picks={feedback.id: picks}))
    provide.assert_called_once_with(picks)
    user_input.assert_not_called()
    assert [q.selected_options for q in feedback.tool_execution.user_feedback_schema] == [["Medium"], []]
    assert feedback.is_resolved()


def test_an_error_before_the_run_is_logged_and_answered_with_the_error_notice(caplog):
    entity = _entity()
    with (
        debug_logs(caplog),
        _checked(entity) as (_, client),
        teams_http(fallback=_roster(_ACCOUNT)) as http,
        patch(
            "agno.os.interfaces.msteams.router.resolve_principal_authorization",
            new_callable=AsyncMock,
            side_effect=RuntimeError("private-error"),
        ),
    ):
        assert client.post("/messages", json=_teams_activity()).status_code == 200
    entity.arun.assert_not_awaited()
    assert [post["text"] for post in _posts(http, "message")] == [_ERROR]
    assert "MSTeams: error processing activity: RuntimeError at " in caplog.text
    assert "private-error" not in caplog.text


def test_a_stream_close_error_after_the_reply_is_logged_and_the_reply_stands(caplog):
    real_aclose = MSTeamsStream.aclose

    async def failing_aclose(self):
        await real_aclose(self)
        raise RuntimeError("private-error")

    events = [RunContentEvent(content="Hi"), RunOutput(run_id="run", content="Hi")]
    with debug_logs(caplog), patch.object(MSTeamsStream, "aclose", failing_aclose):
        assert _run_streamed(Agent(id="agent", telemetry=False), events) == [("streaming", "Hi"), ("final", "Hi")]
    assert "MSTeams: stream close failed: RuntimeError at test_msteams_hitl.py:" in caplog.text
    assert "error processing activity" not in caplog.text
    assert "private-error" not in caplog.text


# === Paused runs in a chat ===


class _ScriptedModel(Model):
    """Answers a message starting "do" with its script, one turn of tool calls per model call, then "all done"; any
    other message gets "re <its first line>". Records the tool results each answer is given."""

    def __init__(self, *script, text=None):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.script = script
        self.text = text
        self.step = 0
        self.made = 0
        self.tool_results_seen: List[Any] = []

    def _next(self, messages):
        last = messages[-1]
        if last.role == "user":
            if not str(last.content).startswith("do"):
                return f"re {str(last.content).splitlines()[0]}", None
            self.step = 0
        else:
            self.step += 1
        if self.step >= len(self.script):
            results = []
            for message in reversed(messages):
                if message.role != "tool":
                    break
                results.insert(0, message.content)
            self.tool_results_seen.extend(results)
            return "all done", None
        calls = []
        for name, arguments in self.script[self.step]:
            self.made += 1
            function = {"name": name, "arguments": json.dumps(arguments)}
            calls.append({"id": f"call_{self.made}", "type": "function", "function": function})
        return (self.text if self.step == 0 else None), calls

    def invoke(self, messages=None, *args, **kwargs):
        content, calls = self._next(messages or [])
        return ModelResponse(role="assistant", content=content, tool_calls=calls or [])

    async def ainvoke(self, messages=None, *args, **kwargs):
        return self.invoke(messages)

    def invoke_stream(self, messages=None, *args, **kwargs):
        content, calls = self._next(messages or [])
        if content:
            yield ModelResponse(role="assistant", content=content)
        if calls:
            yield ModelResponse(role="assistant", tool_calls=calls)

    async def ainvoke_stream(self, messages=None, *args, **kwargs):
        for delta in self.invoke_stream(messages):
            yield delta

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def _tools(ran):
    """Tools that record each call in `ran`."""

    @tool(requires_confirmation=True)
    def delete_file(path: str) -> str:
        """Delete a file."""
        ran.append(("delete_file", path))
        return f"deleted {path}"

    @tool(requires_confirmation=True)
    def archive(path: str) -> str:
        """Archive a file."""
        ran.append(("archive", path))
        return f"archived {path}"

    @tool(requires_user_input=True, user_input_fields=["to"])
    def send_email(to: str, subject: str) -> str:
        """Send an email."""
        ran.append(("send_email", to, subject))
        return f"sent to {to}"

    def look_up(query: str) -> str:
        """Look something up."""
        ran.append(("look_up", query))
        return "found it"

    return [delete_file, archive, send_email, look_up]


def _agent(tmp_path, *script, ran=None, text=None, **options):
    return Agent(
        id="agent",
        model=_ScriptedModel(*script, text=text),
        tools=_tools([] if ran is None else ran),
        db=SqliteDb(db_file=str(tmp_path / "hitl.db")),
        telemetry=False,
        **options,
    )


def _card_lines(card: dict) -> List[str]:
    return [run["text"] for block in card["body"] if block["type"] == "RichTextBlock" for run in block["inlines"]]


def _seen(http, start: int = 0) -> List[tuple]:
    """What the chat got from request `start` on, in order: (kind, text) per message or stream update, ("card", None)
    per posted card and ("edit", first line) per card edit; the typing indicator is left out."""
    shown: List[tuple] = []
    for request in http.requests[start:]:
        body = json.loads(request.content or b"{}")
        info = next((e for e in body.get("entities") or [] if e["type"] == "streaminfo"), None)
        if request.method == "GET" or (body.get("type") == "typing" and info is None):
            continue
        if body.get("attachments"):
            card = body["attachments"][0]["content"]
            shown.append(("edit", _card_lines(card)[0]) if request.method == "PUT" else ("card", None))
            continue
        shown.append((info["streamType"] if info else "message", body.get("text")))
    return shown


def _card_posts(http) -> List[dict]:
    return [
        json.loads(request.content)
        for request in http.requests
        if request.method == "POST" and json.loads(request.content or b"{}").get("attachments")
    ]


@contextmanager
def _chat_with(agent, *replies, fallback=201, **options):
    """A client for `agent` in the credential-free mode, with typing quiet and Teams' requests recorded."""
    with (
        _webhook(agent=agent, **options) as client,
        patch(_TYPING, new_callable=AsyncMock),
        streaming_http(*replies, fallback=fallback) as (_, http),
    ):
        yield client, http


@pytest.mark.parametrize(
    "text,expected",
    [
        # Core's own paused text is not the run's answer
        (None, [("message", "Awaiting approval of delete_file"), ("card", None)]),
        (
            "I will delete it.",
            [("message", "I will delete it."), ("message", "Awaiting approval of delete_file"), ("card", None)],
        ),
    ],
    ids=["default-text", "model-text"],
)
def test_a_paused_run_sent_whole_shows_its_text_then_its_waiting_line_then_one_card(tmp_path, text, expected):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a.txt"})], ran=ran, text=text)
    with _chat_with(agent, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it")).status_code == 200
    assert _seen(http) == expected
    (post,) = _card_posts(http)
    # A reply to the person's message, from the bot
    assert (post["replyToId"], post["from"]) == ("request", _BOT)
    data = post["attachments"][0]["content"]["actions"][0]["data"]
    run = agent.get_run_output(run_id=data["run_id"], session_id=data["session_id"])
    assert run.status == RunStatus.paused
    assert data["requirement_ids"] == [r.id for r in run.active_requirements]
    assert ran == []


def test_a_streamed_pause_after_a_status_ends_on_one_line_per_requirement(tmp_path):
    agent = Agent(id="agent", db=SqliteDb(db_file=str(tmp_path / "hitl.db")), telemetry=False)
    paused = RunOutput(
        run_id="run-1",
        session_id="msteams:agent:c",
        status=RunStatus.paused,
        requirements=[_confirmation(), _confirmation(tool_call_id="call-2", tool_name="archive")],
    )
    events = [ToolCallStartedEvent(tool=ToolExecution(tool_name="look_up")), paused]
    lines = "Awaiting approval of delete_file\n\nAwaiting approval of archive"
    # Each line is its own paragraph, and the status is not the answer; the card follows
    assert _run_streamed(agent, events) == [
        ("informative", "Running look_up"),
        ("streaming", lines),
        ("final", lines),
        ("message", None),
    ]


def test_a_streamed_pause_after_text_keeps_the_text_and_the_lines_follow(tmp_path):
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], text="Let me check")
    with _chat_with(agent) as (client, http):
        assert client.post("/messages", json=_activity(text="do it")).status_code == 200
    assert _seen(http) == [
        ("streaming", "Let me check"),
        ("final", "Let me check"),
        ("message", "Awaiting approval of delete_file"),
        ("card", None),
    ]


def test_a_card_teams_refuses_is_followed_by_the_approval_notice(tmp_path):
    def route(request):
        if json.loads(request.content or b"{}").get("attachments"):
            return httpx2.Response(400, json={})
        return httpx2.Response(201, json={"id": "sent"})

    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    with _chat_with(agent, fallback=route, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it")).status_code == 200
    assert _seen(http) == [
        ("message", "Awaiting approval of delete_file"),
        ("card", None),
        ("message", _APPROVAL),
    ]


def _confirmation(**tool) -> RunRequirement:
    fields = {"tool_call_id": "call-1", "tool_name": "delete_file", "tool_args": {"path": "a"}, **tool}
    return RunRequirement(tool_execution=ToolExecution(requires_confirmation=True, **fields))


def _notice_case(case, tmp_path):
    """The entity, its paused output and the interface options of a pause that keeps today's notice."""
    db = SqliteDb(db_file=str(tmp_path / "notice.db"))
    requirement = _confirmation()
    options: dict = {}
    if case == "approval-required":
        requirement = _confirmation(approval_type="required")
    elif case == "approval-audit":
        requirement = _confirmation(approval_type="audit")
    elif case == "resume-state":
        requirement = _confirmation(resume_state={"round": 1})
    elif case == "url-action":
        tool_execution = ToolExecution(
            tool_name="sign_in", requires_url_action=True, url_requests=[{"url": "https://e", "message": "m"}]
        )
        requirement = RunRequirement(tool_execution=tool_execution)
    elif case == "empty-form":
        requirement = RunRequirement(
            tool_execution=ToolExecution(tool_name="send_email", requires_user_input=True, user_input_schema=[])
        )
    elif case == "cards-off":
        options["hitl_cards"] = False
    paused = {"run_id": "run-1", "session_id": "msteams:agent:c", "status": RunStatus.paused}
    if case == "team":
        member = Agent(id="member", telemetry=False)
        entity = Team(id="agent", members=[member], db=db, telemetry=False)
        return {"team": entity}, TeamRunOutput(**paused, requirements=[requirement]), options
    if case == "workflow":
        entity = Workflow(id="agent", db=db, steps=[Step(name="s", agent=Agent(telemetry=False))], telemetry=False)
        return {"workflow": entity}, WorkflowRunOutput(**paused), options
    if case == "remote":
        entity = RemoteAgent(base_url="https://remote.example", agent_id="agent")
    else:
        entity = Agent(id="agent", db=None if case == "no-db" else db, telemetry=False)
    return {"agent": entity}, RunOutput(**paused, requirements=[requirement]), options


@pytest.mark.parametrize(
    "case",
    [
        "approval-required",
        "approval-audit",
        "resume-state",
        "url-action",
        "empty-form",
        "team",
        "workflow",
        "remote",
        "no-db",
        "cards-off",
    ],
)
def test_a_pause_a_card_cannot_answer_keeps_the_approval_notice(case, tmp_path):
    mount, output, options = _notice_case(case, tmp_path)
    (entity,) = mount.values()
    app = FastAPI()
    with (
        # A remote agent would read its name and db from its server
        patch.object(RemoteAgent, "name", new_callable=PropertyMock, return_value="Remote"),
        patch.object(RemoteAgent, "db", new_callable=PropertyMock, return_value=None),
        patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True),
        patch.object(entity, "arun", new_callable=AsyncMock, return_value=output),
        patch(_TYPING, new_callable=AsyncMock),
        teams_http() as http,
    ):
        app.include_router(MSTeams(**mount, streaming=False, **options).get_router())
        assert TestClient(app).post("/msteams/messages", json=_activity(text="do it")).status_code == 200
    assert _seen(http) == [("message", _APPROVAL)]


# === A card's Submit, checked inside its request ===

_NOT_OWNER = "Only the person who started this request can answer it."
_ALREADY_SUBMITTED = "Already submitted."
_NO_LONGER_WAITING = "This request is no longer waiting."
_NO_LONGER_HERE = "This request can no longer be answered here."
_NOT_RECORDED = "Could not record your answer. Please try again."
_CONTINUING = "Got it, continuing."
_AFTER_THE_TURN = "Got it, I'll continue after the current reply."
_OTHER_ACCOUNT = {**_ACCOUNT, "id": "29:other-sender", "aadObjectId": "other-oid", "name": "Other Name"}


def _card_data(http) -> dict:
    """The Submit data of the last card posted."""
    return _card_posts(http)[-1]["attachments"][0]["content"]["actions"][0]["data"]


def _click(data: dict, values: Optional[dict] = None, invoke_id: str = "click-1", base=None, **overrides) -> dict:
    """A Submit of the card with `data`, from the sender of `_teams_activity` unless `base` is another activity."""
    activity = dict(base if base is not None else _teams_activity(invoke_id))
    activity.pop("text", None)
    action = {"type": "Action.Execute", "verb": "submit", "data": {**data, **(values or {})}}
    return {
        **activity,
        "type": "invoke",
        "name": "adaptiveCard/action",
        "replyToId": "card-1",
        "value": {"trigger": "manual", "action": action},
        **overrides,
    }


def _approve(data: dict) -> dict:
    return {f"{rid}.decision": "approve" for rid in data["requirement_ids"]}


def _answer(response) -> Optional[str]:
    """The text an invoke's answer shows the clicker; None for the empty answer. Either way HTTP 200, never a card."""
    assert response.status_code == 200
    if not response.content:
        return None
    assert response.json().keys() == {"statusCode", "type", "value"}
    assert (response.json()["statusCode"], response.json()["type"]) == (
        200,
        "application/vnd.microsoft.activity.message",
    )
    return response.json()["value"]


@contextmanager
def _checked_chat(agent, fallback=None, **options):
    """`_checked` with typing quiet and Teams' requests recorded; the roster has the usual sender."""
    with (
        _checked(agent, **options) as (app, client),
        patch(_TYPING, new_callable=AsyncMock),
        teams_http(fallback=fallback or _roster(_ACCOUNT)) as http,
    ):
        yield app, client, http


def _stored_runs(agent) -> List[RunOutput]:
    return [run for session in agent.db.get_sessions(session_type=SessionType.AGENT) for run in session.runs or []]


def _ignored(case, data):
    """A Submit-like invoke that gets the empty answer, and what makes it so."""
    submit = _click(data, _approve(data))
    if case == "no-service-url":
        del submit["serviceUrl"]
    elif case == "no-conversation":
        del submit["conversation"]
    elif case == "no-from":
        del submit["from"]
    elif case == "no-reply-to":
        del submit["replyToId"]
    elif case == "automatic":
        submit["value"]["trigger"] = "automatic"
    elif case == "unknown-invoke":
        submit["name"] = "composeExtension/query"
    elif case == "unknown-verb":
        submit["value"]["action"]["verb"] = "refresh"
    elif case == "not-agno":
        submit["value"]["action"]["data"] = {**submit["value"]["action"]["data"], "agno_hitl": 2}
    elif case == "bot-sender":
        submit["from"] = {**submit["from"], "role": "bot"}
    return submit


@pytest.mark.parametrize(
    "case",
    [
        "repeated",
        "no-service-url",
        "no-conversation",
        "no-from",
        "no-reply-to",
        "automatic",
        "unknown-invoke",
        "unknown-verb",
        "not-agno",
        "bot-sender",
    ],
)
def test_an_ignored_or_repeated_invoke_gets_the_empty_answer_and_runs_nothing(case, tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    with _checked_chat(agent) as (_, client, http):
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
        if case == "repeated":
            # Marked as seen by an invoke the interface ignores; a redelivery of a message is still "duplicate"
            assert _answer(client.post("/messages", json=_ignored("unknown-invoke", data))) is None
            submit = _click(data, _approve(data))
            assert client.post("/messages", json=_teams_activity("m1", "do it")).json() == {"status": "duplicate"}
        else:
            submit = _ignored(case, data)
        before = len(http.requests)
        assert _answer(client.post("/messages", json=submit)) is None
        assert http.requests[before:] == []
    (run,) = _stored_runs(agent)
    assert (run.status, ran) == (RunStatus.paused, [])


def _refusal(case, agent, app, data, http):
    """The Submit of a refusal case, after setting up what refuses it."""
    values = _approve(data)
    if case == "sender-refused":
        # The sender loses access after the card was posted
        app.state.authorization_enabled = True
        app.state.authorization_provider.aauthorize_route = AsyncMock(return_value=False)
    elif case == "forged-session":
        return _click({**data, "session_id": "msteams:agent:another-chat"}, values)
    elif case == "session-of-a-look-alike-chat":
        return _click({**data, "session_id": data["session_id"] + "-2"}, values)
    elif case == "missing-run":
        return _click({**data, "run_id": "no-such-run"}, values)
    elif case == "completed-run":
        (run,) = _stored_runs(agent)
        for requirement in run.active_requirements:
            requirement.confirm()
        agent.continue_run(
            run_id=run.run_id, requirements=run.active_requirements, session_id=run.session_id, user_id=run.user_id
        )
    elif case == "another-user":
        sender = {"id": _OTHER_ACCOUNT["id"], "aadObjectId": "other-oid", "name": "Other Name"}
        return _click(data, values, **{"from": sender})
    elif case == "unknown-requirements":
        return _click({**data, "requirement_ids": ["no-such-requirement"]}, values)
    elif case == "invalid-values":
        return _click(data, {f"{rid}.decision": "maybe" for rid in data["requirement_ids"]})
    return _click(data, values)


_REFUSALS = {
    "sender-refused": "You don't have access to run this on AgentOS. Ask your admin for access.",
    "forged-session": _NO_LONGER_WAITING,
    "session-of-a-look-alike-chat": _NO_LONGER_WAITING,
    "missing-run": _NO_LONGER_WAITING,
    "completed-run": _NO_LONGER_WAITING,
    "another-user": _NOT_OWNER,
    "unknown-requirements": _NO_LONGER_WAITING,
    # As Slack words it: a heading, then one line per problem
    "invalid-values": "Please fix the following and submit again:\n* delete_file: Approval decision required",
}


@pytest.mark.parametrize("case", list(_REFUSALS))
def test_a_submit_that_fails_a_check_is_told_why_and_nothing_runs(case, tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    with _checked_chat(agent, fallback=_roster(_ACCOUNT, _OTHER_ACCOUNT)) as (app, client, http):
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
        submit = _refusal(case, agent, app, data, http)
        ran_before, runs_before = list(ran), [(r.run_id, r.status) for r in _stored_runs(agent)]
        before = len(http.requests)
        assert _answer(client.post("/messages", json=submit)) == _REFUSALS[case]
        # No reply, card edit or typing in the chat
        assert [r for r in http.requests[before:] if r.method != "GET"] == []
    # Nothing ran, and no forked run was stored
    assert ran == ran_before
    assert [(r.run_id, r.status) for r in _stored_runs(agent)] == runs_before


@pytest.mark.parametrize("mount", ["cards-off", "workflow", "agent-without-db"])
def test_a_submit_to_a_mount_that_cannot_answer_cards_is_refused_and_the_run_stays_paused(mount, tmp_path):
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    with _checked_chat(agent) as (_, client, http):
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
    if mount == "cards-off":
        options: dict = {"agent": agent, "hitl_cards": False}
    elif mount == "workflow":
        options = {"workflow": Workflow(id="agent", db=agent.db, steps=[Step(name="s", agent=agent)], telemetry=False)}
    else:
        options = {"agent": Agent(id="agent", telemetry=False)}
    kind = next(iter(options))
    with _checked_chat(options.pop(kind), kind=kind, **options) as (_, client, http):
        assert _answer(client.post("/messages", json=_click(data, _approve(data)))) == _NO_LONGER_HERE
        assert http.requests == []
    (run,) = _stored_runs(agent)
    assert run.status == RunStatus.paused


@pytest.mark.parametrize(
    "clicker,expected",
    [
        ({"id": "29:any", "aadObjectId": "oid"}, _CONTINUING),
        ({"id": "u"}, _NOT_OWNER),
    ],
    ids=["same-object-id", "teams-id-only"],
)
def test_without_sender_checks_the_clicker_is_identified_as_a_sender_is(clicker, expected, tmp_path):
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    # The message's run belongs to the object id, as a message's would
    sender = {"id": "u", "aadObjectId": "oid", "name": "Priya"}
    with _chat_with(agent, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": sender})).status_code == 200
        data = _card_data(http)
        assert _stored_runs(agent)[0].user_id == "oid"
        submit = _click(data, _approve(data), base=_activity(id="click-1", **{"from": clicker}))
        assert _answer(client.post("/messages", json=submit)) == expected


@pytest.mark.parametrize("failure", ["refused", "raised"])
def test_a_claim_is_released_when_the_reread_refuses_or_raises(failure, tmp_path, caplog):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    real_read = agent.aget_run_output
    reads: list = []

    async def read(**kwargs):
        reads.append(kwargs)
        # The second read is the one after the claim
        if len(reads) == 2:
            if failure == "raised":
                raise RuntimeError("private-error")
            return None
        return await real_read(**kwargs)

    with debug_logs(caplog), _checked_chat(agent) as (_, client, http):
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
        with patch.object(agent, "aget_run_output", side_effect=read):
            first = client.post("/messages", json=_click(data, _approve(data), "click-1"))
            assert _answer(first) == (_NOT_RECORDED if failure == "raised" else _NO_LONGER_WAITING)
            again = client.post("/messages", json=_click(data, _approve(data), "click-2"))
            assert _answer(again) == _CONTINUING
    assert ran == [("delete_file", "a")]
    assert [run.status for run in _stored_runs(agent)] == [RunStatus.completed]
    # Read without the user, as Slack does: the owner is checked against the stored run
    assert reads[0] == {"run_id": data["run_id"], "session_id": data["session_id"]}
    if failure == "raised":
        assert "MSTeams: card submit failed: RuntimeError at " in caplog.text
        assert "private-error" not in caplog.text


@asynccontextmanager
async def _concurrent_routes(agent, count=1, roster=None, **options):
    """`count` apps built from one MSTeams interface with credentials, typing quiet and Teams' requests recorded
    (the roster answered by `roster`), and a client for each that can post with the others at once."""
    import httpx

    from agno.os.interfaces.msteams.security import _VerifiedToken

    with (
        teams_credentials(),
        patch(
            "agno.os.interfaces.msteams.router.verify_bot_framework_token",
            new_callable=AsyncMock,
            return_value=_VerifiedToken({}, None),
        ),
        patch(_TYPING, new_callable=AsyncMock),
        teams_http(fallback=roster or _roster(_ACCOUNT)) as http,
    ):
        interface = MSTeams(agent=agent, **options)
        apps = [FastAPI() for _ in range(count)]
        for app in apps:
            app.include_router(interface.get_router())
        async with AsyncExitStack() as stack:
            clients = [
                await stack.enter_async_context(
                    httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teams")
                )
                for app in apps
            ]
            yield SimpleNamespace(clients=clients, http=http, interface=interface, apps=apps)


@pytest.mark.parametrize("rebuilt", [False, True], ids=["same-routes", "routes-built-again"])
async def test_a_second_submit_while_the_first_is_handled_is_already_submitted(rebuilt, tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    real_read = agent.aget_run_output
    reads: list = []

    async def read(**kwargs):
        reads.append(kwargs)
        if len(reads) == 2:
            # The first Submit's read after its claim waits here
            await release.wait()
        return await real_read(**kwargs)

    async with _concurrent_routes(agent, 2 if rebuilt else 1) as teams:
        http = teams.http
        first_client, second_client = teams.clients[0], teams.clients[-1]
        await first_client.post("/msteams/messages", json=_teams_activity("m1", "do it"))
        data = _card_data(http)
        with patch.object(agent, "aget_run_output", side_effect=read):
            first = asyncio.create_task(
                first_client.post("/msteams/messages", json=_click(data, _approve(data), "click-1"))
            )
            await _until(lambda: len(reads) == 2)
            second = await asyncio.wait_for(
                second_client.post("/msteams/messages", json=_click(data, _approve(data), "click-2")), 2
            )
            assert _answer(second) == _ALREADY_SUBMITTED
            release.set()
            assert _answer(await asyncio.wait_for(first, 5)) == _CONTINUING
    assert ran == [("delete_file", "a")]


@pytest.mark.parametrize("kind", ["groupChat", "channel"])
def test_a_submit_in_a_group_chat_or_channel_says_it_continues(kind, tmp_path):
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    conversation = {"id": f"19:{kind}@thread.v2", "conversationType": kind}
    with _checked_chat(agent) as (_, client, http):
        message = _teams_activity("m1", "do it", conversation=conversation)
        assert client.post("/messages", json=message).status_code == 200
        data = _card_data(http)
        assert _answer(client.post("/messages", json=_click(data, _approve(data), conversation=conversation))) == (
            _CONTINUING
        )


# === The run continued after an accepted Submit ===

_NO_LONGER_ALLOWED = "You can no longer answer this request."
_CHECK_UNAVAILABLE = "Your access could not be checked. Please try again."
_CONTINUE_FAILED = "Could not continue this request."
_BUSY = "Still working on an earlier message in this chat. Send yours again when I reply."
_NO_ACCESS = "You don't have access to run this on AgentOS. Ask your admin for access."
_PRIYA = {"id": "u", "name": "Priya"}


def _dev_click(data: dict, values: dict, invoke_id: str = "click-1", **overrides) -> dict:
    """A Submit from Priya in the credential-free mode's personal chat."""
    return _click(data, values, invoke_id, base=_activity(id=invoke_id, **{"from": _PRIYA}), **overrides)


def _edits(http, start: int = 0) -> List[List[str]]:
    """The lines of each card edit from request `start` on."""
    return [
        _card_lines(json.loads(request.content)["attachments"][0]["content"])
        for request in http.requests[start:]
        if request.method == "PUT"
    ]


def _replies(http, start: int = 0) -> List[dict]:
    """The bodies of the messages, stream updates and cards posted from request `start` on."""
    bodies = [json.loads(request.content or b"{}") for request in http.requests[start:] if request.method == "POST"]
    return [body for body in bodies if body.get("type") != "typing" or body.get("entities")]


@pytest.mark.parametrize("streamed", [False, True], ids=["whole", "streamed"])
def test_an_approved_card_runs_the_tool_once_and_the_reply_goes_to_the_card(streamed, tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    with (
        _chat_with(agent, streaming=streamed) as (client, http),
        patch(_TYPING, new_callable=AsyncMock) as typing,
        patch.object(agent, "acontinue_run", wraps=agent.acontinue_run) as continue_run,
    ):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
        typing.reset_mock()
        before = len(http.requests)
        assert _answer(client.post("/messages", json=_dev_click(data, _approve(data)))) == _CONTINUING
    assert ran == [("delete_file", "a")]
    assert _edits(http, before) == [["Answered by Priya", 'Approved: delete_file(path="a")']]
    assert [request.url.path for request in http.requests[before:] if request.method == "PUT"] == [
        "/v3/conversations/c/activities/card-1"
    ]
    assert _seen(http, before)[-1] == ("final" if streamed else "message", "all done")
    # The continued reply and its typing are replies to the card
    assert {body["replyToId"] for body in _replies(http, before)} == {"card-1"}
    assert typing.await_count > 0
    assert {call.args[3] for call in typing.await_args_list} == {"card-1"}
    # Built here, key by key: the stored owner, and nothing the Submit carried
    (call,) = continue_run.call_args_list
    assert call.args == ()
    assert call.kwargs.keys() == {
        "run_id",
        "requirements",
        "session_id",
        "user_id",
        "stream",
        "stream_events",
        "yield_run_output",
    }
    assert (call.kwargs["run_id"], call.kwargs["session_id"], call.kwargs["user_id"]) == (
        data["run_id"],
        data["session_id"],
        "u",
    )
    assert (call.kwargs["stream"], call.kwargs["stream_events"], call.kwargs["yield_run_output"]) == (
        streamed,
        True,
        True,
    )
    assert [r.id for r in call.kwargs["requirements"]] == data["requirement_ids"]
    assert [run.status for run in _stored_runs(agent)] == [RunStatus.completed]


def test_a_rejected_card_never_runs_the_tool_and_the_model_gets_the_reason(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    with _chat_with(agent, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
        (rid,) = data["requirement_ids"]
        values = {f"{rid}.decision": "reject", f"{rid}.reason": "Wrong folder"}
        before = len(http.requests)
        assert _answer(client.post("/messages", json=_dev_click(data, values))) == _CONTINUING
    assert ran == []
    assert any("Wrong folder" in str(result) for result in agent.model.tool_results_seen)
    # The reason is the model's, not the chat's
    assert _edits(http, before) == [["Answered by Priya", 'Rejected: delete_file(path="a")']]
    assert _seen(http, before)[-1] == ("message", "all done")


def test_an_edited_prefilled_input_is_the_value_the_tool_gets(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("send_email", {"to": "model@example.com", "subject": "Hi"})], ran=ran)
    with _chat_with(agent, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        card = _card_posts(http)[-1]["attachments"][0]["content"]
        data = card["actions"][0]["data"]
        (rid,) = data["requirement_ids"]
        prefilled = {item["id"]: item["value"] for item in card["body"] if item.get("id", "").startswith(rid)}
        assert prefilled == {f"{rid}.field.to": "model@example.com", f"{rid}.field.subject": "Hi"}
        # Teams sends every box, the edited one and the one left as prefilled
        values = {f"{rid}.field.to": "edited@example.com", f"{rid}.field.subject": "Hi"}
        assert _answer(client.post("/messages", json=_dev_click(data, values))) == _CONTINUING
    assert ran == [("send_email", "edited@example.com", "Hi")]


@pytest.mark.parametrize("streamed", [False, True], ids=["whole", "streamed"])
def test_the_continued_run_carries_its_owners_authority(streamed, tmp_path):
    from agno.run.authorization import current_authorization

    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    seen: list = []

    def principal():
        authority = current_authorization()
        return authority.context.principal_id if authority else None

    def continue_run(**kwargs):
        async def events():
            seen.append(principal())
            yield RunContentEvent(content="answer")
            seen.append(principal())
            yield RunOutput(run_id=kwargs["run_id"], content="answer")

        async def respond():
            seen.append(principal())
            return RunOutput(run_id=kwargs["run_id"], content="answer")

        return events() if kwargs["stream"] else respond()

    with _checked_chat(agent, streaming=streamed) as (app, client, http):
        app.state.authorization_enabled = True
        app.state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
        with patch.object(agent, "acontinue_run", side_effect=continue_run):
            assert _answer(client.post("/messages", json=_click(data, _approve(data)))) == _CONTINUING
    assert seen == ["tenant:sentinel-oid"] * (2 if streamed else 1)
    assert "answer" in json.dumps(_posts(http, "message") + _posts(http, "typing"))
    assert current_authorization() is None


def _live_roster(accounts: dict):
    """Bot Connector answers from `accounts`, which a test may change between requests."""

    def route(request):
        return _roster(*accounts.values())(request)

    return route


async def test_in_a_personal_chat_the_card_waits_for_the_turn_then_is_answered(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    events: list = []
    # Sent whole, so the held message's run is awaited, not streamed
    async with _concurrent_routes(agent, streaming=False) as teams:
        (client,) = teams.clients
        await client.post("/msteams/messages", json=_teams_activity("m1", "do it"))
        data = _card_data(teams.http)
        with patch.object(agent, "arun", _held_until(release, events)):
            held = asyncio.create_task(client.post("/msteams/messages", json=_teams_activity("m2", "long")))
            await _until(lambda: len(events) > 0)
            before = len(teams.http.requests)
            # Its answer reaches this client only once its continuation ends
            submit = asyncio.create_task(client.post("/msteams/messages", json=_click(data, _approve(data))))
            await _until(lambda: data["run_id"] in teams.interface._state.claims)
            await asyncio.sleep(0.1)
            assert (_edits(teams.http, before), ran) == ([], [])
            release.set()
            await asyncio.wait_for(held, 5)
            assert _answer(await asyncio.wait_for(submit, 5)) == _AFTER_THE_TURN
    assert ran == [("delete_file", "a")]
    assert _seen(teams.http, before) == [
        ("message", "re long"),
        ("edit", "Answered by Sentinel Name"),
        ("message", "all done"),
    ]
    assert teams.interface._state.claims == set()


def _during_the_wait(case, teams, accounts):
    """Change what the sender check finds while the Submit waits for the chat's turn; returns patches to hold."""
    if case == "continued-elsewhere":
        return []
    app = teams.apps[0]
    # The roster account cached at the click is read again
    teams.interface._state.member_cache._entries.clear()
    if case == "access-removed":
        app.state.authorization_provider.aauthorize_route = AsyncMock(return_value=False)
    elif case == "principal-changed":
        accounts[_ACCOUNT["id"]] = {**_ACCOUNT, "userPrincipalName": "renamed@example.com"}
    elif case == "roster-unavailable":
        accounts.clear()
    elif case == "directory-unavailable":
        app.state.user_store = SimpleNamespace(aget=AsyncMock(side_effect=RuntimeError("private-error")))
        app.state.user_auto_provision = True
        app.state.user_directory_fail_closed = True
    elif case == "check-raises":
        return [
            patch(
                "agno.os.interfaces.msteams.router.resolve_principal_authorization",
                new_callable=AsyncMock,
                side_effect=RuntimeError("private-error"),
            )
        ]
    return []


_WAIT_OUTCOMES = {
    "continued-elsewhere": ("edit", _NO_LONGER_WAITING),
    "access-removed": ("edit", _NO_LONGER_ALLOWED),
    "principal-changed": ("edit", _NO_LONGER_ALLOWED),
    "roster-unavailable": ("message", _CHECK_UNAVAILABLE),
    "directory-unavailable": ("message", _CHECK_UNAVAILABLE),
    "check-raises": ("message", _CHECK_UNAVAILABLE),
}


@pytest.mark.parametrize("case", list(_WAIT_OUTCOMES))
async def test_what_changes_during_the_wait_for_the_turn_is_checked_before_the_run_continues(case, tmp_path, caplog):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    events: list = []
    accounts = {_ACCOUNT["id"]: dict(_ACCOUNT)}
    options = {"resolve_user_identity": True} if case == "principal-changed" else {}
    async with _concurrent_routes(agent, roster=_live_roster(accounts), streaming=False, **options) as teams:
        (client,) = teams.clients
        teams.apps[0].state.authorization_enabled = True
        teams.apps[0].state.authorization_provider = SimpleNamespace(aauthorize_route=AsyncMock(return_value=True))
        await client.post("/msteams/messages", json=_teams_activity("m1", "do it"))
        data = _card_data(teams.http)
        with debug_logs(caplog), patch.object(agent, "arun", _held_until(release, events)):
            held = asyncio.create_task(client.post("/msteams/messages", json=_teams_activity("m2", "long")))
            await _until(lambda: len(events) > 0)
            submit = asyncio.create_task(client.post("/msteams/messages", json=_click(data, _approve(data))))
            await _until(lambda: data["run_id"] in teams.interface._state.claims)
            if case == "continued-elsewhere":
                (run,) = _stored_runs(agent)
                for requirement in run.active_requirements:
                    requirement.confirm()
                await agent.acontinue_run(
                    run_id=run.run_id,
                    requirements=run.active_requirements,
                    session_id=run.session_id,
                    user_id=run.user_id,
                )
            ran_before = list(ran)
            held_patches = _during_the_wait(case, teams, accounts)
            for held_patch in held_patches:
                held_patch.start()
            before = len(teams.http.requests)
            try:
                release.set()
                await asyncio.wait_for(held, 5)
                assert _answer(await asyncio.wait_for(submit, 5)) == _AFTER_THE_TURN
            finally:
                for held_patch in held_patches:
                    held_patch.stop()
        kind, text = _WAIT_OUTCOMES[case]
        assert [shown for shown in _seen(teams.http, before) if shown != ("message", "re long")] == [(kind, text)]
        # Nothing ran for the Submit, and no forked run was stored
        assert ran == ran_before
        assert len(_stored_runs(agent)) == 1
        assert teams.interface._state.claims == set()
        if kind == "message":
            # The card is still a form: a later Submit, once the check works again, continues the run
            accounts[_ACCOUNT["id"]] = dict(_ACCOUNT)
            teams.apps[0].state.user_store = None
            again = await client.post("/msteams/messages", json=_click(data, _approve(data), "click-2"))
            assert _answer(again) == _CONTINUING
            assert ran == [("delete_file", "a")]
    assert "private-error" not in caplog.text


async def test_a_submit_that_waits_too_long_for_the_turn_is_not_run_and_the_card_stays(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    events: list = []
    with patch.object(router_module, "_TURN_WAIT_SECONDS", 0.1):
        async with _concurrent_routes(agent, streaming=False) as teams:
            (client,) = teams.clients
            await client.post("/msteams/messages", json=_teams_activity("m1", "do it"))
            data = _card_data(teams.http)
            with patch.object(agent, "arun", _held_until(release, events)):
                held = asyncio.create_task(client.post("/msteams/messages", json=_teams_activity("m2", "long")))
                await _until(lambda: len(events) > 0)
                before = len(teams.http.requests)
                submit = client.post("/msteams/messages", json=_click(data, _approve(data)))
                assert _answer(await asyncio.wait_for(submit, 2)) == _AFTER_THE_TURN
                assert _seen(teams.http, before) == [("message", _BUSY)]
                release.set()
                await asyncio.wait_for(held, 5)
            assert ran == []
            assert teams.interface._state.claims == set()
            (run,) = _stored_runs(agent)
            assert run.status == RunStatus.paused


async def test_a_submit_cancelled_while_it_waits_for_the_turn_releases_its_claim(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    events: list = []
    async with _concurrent_routes(agent, streaming=False) as teams:
        (client,) = teams.clients
        await client.post("/msteams/messages", json=_teams_activity("m1", "do it"))
        data = _card_data(teams.http)
        with patch.object(agent, "arun", _held_until(release, events)):
            held = asyncio.create_task(client.post("/msteams/messages", json=_teams_activity("m2", "long")))
            await _until(lambda: len(events) > 0)
            submit = asyncio.create_task(client.post("/msteams/messages", json=_click(data, _approve(data))))
            await _until(lambda: data["run_id"] in teams.interface._state.claims)
            submit.cancel()
            with pytest.raises(asyncio.CancelledError):
                await submit
            assert teams.interface._state.claims == set()
            release.set()
            await asyncio.wait_for(held, 5)
        again = await client.post("/msteams/messages", json=_click(data, _approve(data), "click-2"))
        assert _answer(again) == _CONTINUING
    assert ran == [("delete_file", "a")]


async def test_in_a_group_chat_the_run_continues_at_once_without_a_second_check(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    release = asyncio.Event()
    events: list = []
    group = {"id": "19:group@thread.v2", "conversationType": "groupChat"}
    async with _concurrent_routes(agent, streaming=False) as teams:
        (client,) = teams.clients
        await client.post("/msteams/messages", json=_teams_activity("m1", "do it", conversation=group))
        data = _card_data(teams.http)
        checks = AsyncMock(wraps=router_module.resolve_principal_authorization)
        with (
            patch.object(agent, "arun", _held_until(release, events)),
            patch("agno.os.interfaces.msteams.router.resolve_principal_authorization", checks),
        ):
            held = asyncio.create_task(
                client.post("/msteams/messages", json=_teams_activity("m2", "long", conversation=group))
            )
            await _until(lambda: len(events) > 0)
            checks.reset_mock()
            before = len(teams.http.requests)
            # Answered while the other message still runs: group chats take no turns
            submit = client.post("/msteams/messages", json=_click(data, _approve(data), conversation=group))
            assert _answer(await asyncio.wait_for(submit, 5)) == _CONTINUING
            assert checks.await_count == 1
            assert ran == [("delete_file", "a")]
            assert _seen(teams.http, before) == [("edit", "Answered by Sentinel Name"), ("message", "all done")]
            release.set()
            await asyncio.wait_for(held, 5)


async def _not_found(**kwargs):
    raise RunNotFoundError("No runs found for run ID private-run")


async def _not_found_stream(**kwargs):
    raise RunNotFoundError("No runs found for run ID private-run")
    yield  # makes this an async generator, which raises on its first read


@pytest.mark.parametrize(
    "failure,streamed",
    [
        ("reread-raises", False),
        ("apply-raises", False),
        ("run-not-found", False),
        ("run-not-found", True),
    ],
    ids=["reread-raises", "apply-raises", "run-not-found-whole", "run-not-found-streamed"],
)
def test_a_continuation_that_fails_before_its_reply_shows_the_failure_card_and_one_error_notice(
    failure, streamed, tmp_path, caplog
):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    real_read = agent.aget_run_output
    reads: list = []

    async def read(**kwargs):
        reads.append(kwargs)
        # The third read is the continuation's own
        if len(reads) == 3:
            raise RuntimeError("private-error")
        return await real_read(**kwargs)

    with _chat_with(agent, streaming=streamed) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
        before = len(http.requests)
        if failure == "reread-raises":
            failing = patch.object(agent, "aget_run_output", side_effect=read)
        elif failure == "apply-raises":
            failing = patch("agno.os.interfaces.msteams.hitl.apply_answers", side_effect=RuntimeError("private-error"))
        else:
            failing = patch.object(agent, "acontinue_run", side_effect=_not_found_stream if streamed else _not_found)
        with debug_logs(caplog), failing:
            assert _answer(client.post("/messages", json=_dev_click(data, _approve(data)))) == _CONTINUING
    answered = [] if failure == "reread-raises" else [("edit", "Answered by Priya")]
    assert _seen(http, before) == [*answered, ("edit", _CONTINUE_FAILED), ("message", _ERROR)]
    assert ran == []
    error = "RunNotFoundError" if failure == "run-not-found" else "RuntimeError"
    assert f"MSTeams: card submit could not continue: run_id={data['run_id']}, {error} at " in caplog.text
    assert "private" not in caplog.text


def _after_the_reply_started(ending):
    """A continue whose run ends badly once its reply has started."""

    def continue_run(**kwargs):
        async def events():
            if ending == "raises-after-text":
                yield RunContentEvent(content="partial")
                raise RuntimeError("private-error")
            yield RunErrorEvent(run_id=kwargs["run_id"], content="private-error")

        async def respond():
            if ending == "empty":
                return RunOutput(run_id=kwargs["run_id"], content="")
            status = RunStatus.error if ending == "error" else RunStatus.cancelled
            return RunOutput(run_id=kwargs["run_id"], status=status, content="private-error")

        return events() if kwargs["stream"] else respond()

    return continue_run


@pytest.mark.parametrize(
    "ending,streamed",
    [("error", False), ("cancelled", False), ("empty", False), ("error-event", True), ("raises-after-text", True)],
)
def test_a_continuation_that_fails_after_its_reply_started_keeps_the_answered_card(ending, streamed, tmp_path, caplog):
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})])
    with _chat_with(agent, streaming=streamed) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
        before = len(http.requests)
        with debug_logs(caplog), patch.object(agent, "acontinue_run", side_effect=_after_the_reply_started(ending)):
            assert _answer(client.post("/messages", json=_dev_click(data, _approve(data)))) == _CONTINUING
    # The message path's ending: one error notice, and the card stays answered
    assert _edits(http, before) == [["Answered by Priya", 'Approved: delete_file(path="a")']]
    texts = [text for _, text in _seen(http, before)]
    assert texts.count(_ERROR) == 1
    assert "could not continue" not in caplog.text
    assert "private-error" not in caplog.text


def test_a_second_persons_run_in_a_shared_chat_cannot_continue(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    group = {"id": "19:group@thread.v2", "conversationType": "groupChat"}
    other = {"id": _OTHER_ACCOUNT["id"], "aadObjectId": "other-oid", "name": "Other Name"}
    with _checked_chat(agent, fallback=_roster(_ACCOUNT, _OTHER_ACCOUNT)) as (_, client, http):
        # The chat's session is the first sender's
        assert client.post("/messages", json=_teams_activity("m1", "hello", conversation=group)).status_code == 200
        message = _teams_activity("m2", "do it", conversation=group, **{"from": other})
        assert client.post("/messages", json=message).status_code == 200
        data = _card_data(http)
        before = len(http.requests)
        submit = _click(data, _approve(data), conversation=group, **{"from": other})
        assert _answer(client.post("/messages", json=submit)) == _CONTINUING
    assert _seen(http, before) == [
        ("edit", "Answered by Other Name"),
        ("edit", _CONTINUE_FAILED),
        ("message", _ERROR),
    ]
    assert ran == []


def test_a_submit_after_a_restart_continues_from_the_stored_run(tmp_path):
    ran: list = []
    with _chat_with(_agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran), streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
    # A new process: a new agent and db on the same file, a new interface and state; only the disk links them
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    app = FastAPI()
    with (
        patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True),
        patch(_TYPING, new_callable=AsyncMock),
        teams_http() as http,
    ):
        app.include_router(MSTeams(agent=agent, streaming=False).get_router())
        response = TestClient(app).post("/msteams/messages", json=_dev_click(data, _approve(data)))
        assert _answer(response) == _CONTINUING
    assert ran == [("delete_file", "a")]
    assert _seen(http) == [("edit", "Answered by Priya"), ("message", "all done")]


def test_a_run_that_pauses_again_gets_a_new_card_and_both_are_answered_twice_over(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], [("archive", {"path": "b"})], ran=ran)
    with _chat_with(agent, streaming=False) as (client, http):
        for round_ in range(2):
            message = _activity(id=f"m{round_}", text="do it", **{"from": _PRIYA})
            assert client.post("/messages", json=message).status_code == 200
            first = _card_data(http)
            before = len(http.requests)
            click = _dev_click(first, _approve(first), f"click-{round_}-1")
            assert _answer(client.post("/messages", json=click)) == _CONTINUING
            # The run paused again: a new card, as a reply to the answered one
            assert _seen(http, before) == [
                ("edit", "Answered by Priya"),
                ("message", "Awaiting approval of archive"),
                ("card", None),
            ]
            assert _card_posts(http)[-1]["replyToId"] == "card-1"
            second = _card_data(http)
            assert second["run_id"] == first["run_id"] and second["requirement_ids"] != first["requirement_ids"]
            before = len(http.requests)
            click = _dev_click(second, _approve(second), f"click-{round_}-2", replyToId="card-2")
            assert _answer(client.post("/messages", json=click)) == _CONTINUING
            assert _seen(http, before) == [("edit", "Answered by Priya"), ("message", "all done")]
    assert ran == [("delete_file", "a"), ("archive", "b")] * 2
    assert [run.status for run in _stored_runs(agent)] == [RunStatus.completed] * 2


def test_a_new_message_while_a_card_waits_runs_and_the_card_still_works(tmp_path):
    ran: list = []
    agent = _agent(tmp_path, [("delete_file", {"path": "a"})], ran=ran)
    with _chat_with(agent, streaming=False) as (client, http):
        assert client.post("/messages", json=_activity(text="do it", **{"from": _PRIYA})).status_code == 200
        data = _card_data(http)
        before = len(http.requests)
        assert client.post("/messages", json=_activity(id="m2", text="hello", **{"from": _PRIYA})).status_code == 200
        assert _seen(http, before) == [("message", "re hello")]
        before = len(http.requests)
        assert _answer(client.post("/messages", json=_dev_click(data, _approve(data)))) == _CONTINUING
    assert ran == [("delete_file", "a")]
    assert _seen(http, before) == [("edit", "Answered by Priya"), ("message", "all done")]


# === What the interface logs ===


@pytest.mark.parametrize("streamed", [False, True], ids=["whole", "streamed"])
def test_a_pause_and_its_submit_log_no_argument_value_reason_name_or_user_id(streamed, tmp_path, caplog):
    ran: list = []
    script = [("delete_file", {"path": "secret-path-1"}), ("send_email", {"to": "secret-to-2", "subject": "secret-3"})]
    # A run without debug_mode sets Agno's logger back to INFO, which would hide the interface's debug lines
    agent = _agent(tmp_path, script, ran=ran, debug_mode=True)
    with debug_logs(caplog), _checked_chat(agent, streaming=streamed) as (_, client, http):
        assert client.post("/messages", json=_teams_activity("m1", "do it")).status_code == 200
        data = _card_data(http)
        delete, email = data["requirement_ids"]
        values = {
            f"{delete}.decision": "reject",
            f"{delete}.reason": "secret-reason-4",
            f"{email}.field.to": "secret-value-5",
            f"{email}.field.subject": "secret-3",
        }
        assert _answer(client.post("/messages", json=_click(data, values))) == _CONTINUING
    assert ran == [("send_email", "secret-value-5", "secret-3")]
    # Core's own debug lines carry them, so the capture saw the whole run
    assert "secret-reason-4" in caplog.text and "sentinel-oid" in caplog.text
    lines = [record.getMessage() for record in caplog.records if record.getMessage().startswith("MSTeams:")]
    assert f"MSTeams: run paused for a card: run_id={data['run_id']}" in lines
    assert f"MSTeams: card submitted: run_id={data['run_id']}" in lines
    # The sender is "Sentinel Name", Teams id "29:sentinel-sender", object id "sentinel-oid", principal
    # "tenant:sentinel-oid"
    assert not [line for line in lines if "secret" in line or "sentinel" in line.lower()]
