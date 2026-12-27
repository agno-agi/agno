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
