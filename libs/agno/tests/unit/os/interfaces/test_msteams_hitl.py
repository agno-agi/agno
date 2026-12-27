import importlib.util
import os
import sys

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx2
from microsoft_teams.cards import AdaptiveCard, RichTextBlock, TextRun

from agno.os.interfaces.msteams import helpers

from .test_msteams_helpers import _make_config, debug_logs, teams_http

_BOT = {"id": "28:bot", "name": "Bot"}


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
