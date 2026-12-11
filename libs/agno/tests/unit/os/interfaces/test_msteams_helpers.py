import asyncio
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, List, Optional, Tuple
from unittest.mock import AsyncMock, patch

import pytest

# The Teams SDK loads a .env from the working directory when it is first imported; these tests must not read one
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
pytest.importorskip("microsoft_teams.apps", reason="microsoft-teams-apps not installed")
os.environ.pop("PYTHON_DOTENV_DISABLED")

import httpx
import httpx2
from pydantic import BaseModel

from agno.os.interfaces.msteams import helpers, state
from agno.os.interfaces.msteams.helpers import (
    ActivityContent,
    MSTeamsConfig,
    _get_bot_token,
    download_attachments_async,
    send_teams_message_async,
    typing_indicator_async,
)
from agno.os.interfaces.msteams.state import build_conversation_ref, extract_conversation_ref, merge_conversation_ref


class TeamsHttp:
    """The Bot Connector at the Teams SDK's HTTP boundary: records each request and answers from a script.

    A script entry is a status code, an ``httpx2.Response``, or a callable taking the request; ``fallback``, one of
    those too, answers every request after the script.
    """

    def __init__(self, responses: List[Any], fallback: Any = 201) -> None:
        self.requests: List[httpx2.Request] = []
        self.token = AsyncMock(return_value="bot-token")
        # Set a clock to record when each request reaches the transport
        self.clock: Optional[Callable[[], float]] = None
        self.times: List[float] = []
        self._responses = list(responses)
        self._fallback = fallback

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.clock is not None:
            self.times.append(self.clock())
        reply = self._responses.pop(0) if self._responses else self._fallback
        if callable(reply):
            return reply(request)
        if isinstance(reply, int):
            return httpx2.Response(reply, json={"id": "sent"} if reply < 300 else {})
        return reply

    @property
    def bodies(self) -> List[dict]:
        return [json.loads(request.content) for request in self.requests]


@contextmanager
def teams_http(*responses: Any, real_token: bool = False, fallback: Any = 201) -> Iterator[TeamsHttp]:
    """Patch the SDK's HTTP client; the bot token is stubbed unless ``real_token`` keeps Agno's cached fetch."""
    http = TeamsHttp(list(responses), fallback)
    factory = httpx2.AsyncClient
    with (
        patch(
            "httpx2.AsyncClient", side_effect=lambda **kwargs: factory(transport=httpx2.MockTransport(http), **kwargs)
        ),
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", _get_bot_token if real_token else http.token),
    ):
        yield http


@contextmanager
def teams_credentials(app_id: str = "app-id") -> Iterator[None]:
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": app_id, "MICROSOFT_APP_PASSWORD": "secret", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        yield


real_sleep = asyncio.sleep


class Clock:
    """A monotonic clock that sleeping moves forward, so pacing is measured without waiting.

    Long waits (the 9-minute rotation timer) are recorded in ``long_sleeps`` and end only when a test calls
    ``wake()``.
    """

    def __init__(self) -> None:
        self.now = 100.0
        self.long_sleeps: List[float] = []
        self._wake: Optional[asyncio.Event] = None

    def __call__(self) -> float:
        return self.now

    def wake(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def sleep(self, seconds: float) -> None:
        if seconds >= 10:
            self.long_sleeps.append(seconds)
            self._wake = self._wake or asyncio.Event()
            await self._wake.wait()
        self.now += max(seconds, 0)
        await real_sleep(0)


@contextmanager
def streaming(*replies: Any, fallback: Any = 201) -> Iterator[Tuple[Clock, TeamsHttp]]:
    clock = Clock()
    with (
        teams_http(*replies, fallback=fallback) as http,
        patch("agno.os.interfaces.msteams.stream.time.monotonic", clock),
        patch("agno.os.interfaces.msteams.stream.asyncio.sleep", clock.sleep),
    ):
        http.clock = clock
        yield clock, http


def sent(http: TeamsHttp) -> List[Tuple[str, Optional[str]]]:
    """Each request as (kind, text): a stream's informative/streaming/final update, an in-place edit, or a message."""
    kinds = []
    for request, body in zip(http.requests, http.bodies):
        info = next((entity for entity in body.get("entities", []) if entity["type"] == "streaminfo"), None)
        kind = "edit" if request.method == "PUT" else info["streamType"] if info else body["type"]
        kinds.append((kind, body.get("text")))
    return kinds


@contextmanager
def debug_logs(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """Capture Agno's logger and every propagating one at DEBUG, so a test sees every line a run could log."""
    from agno.utils import log

    with (
        patch.object(log, "debug_on", True),
        caplog.at_level(logging.DEBUG),
        caplog.at_level(logging.DEBUG, logger=log.logger.name),
    ):
        yield


@pytest.mark.asyncio
async def test_a_token_response_without_a_token_fails_the_post_with_a_fixed_reason(caplog):
    async def fake_post(self, url, data=None):
        return httpx.Response(200, request=httpx.Request("POST", url), json={"error": "unauthorized_client"})

    with patch("httpx.AsyncClient.post", new=fake_post), teams_http(real_token=True) as http:
        with pytest.raises(RuntimeError):
            await send_teams_message_async("https://svc", "conv", "hello", _make_config())
    assert http.requests == []
    assert "MSTeams: activity post failed: Bot Framework token response missing access_token" in caplog.text


@pytest.mark.asyncio
async def test_concurrent_first_token_requests_fetch_one_token():
    cfg = _make_config()
    forms = []

    async def fake_post(self, url, data=None):
        forms.append(data)
        # The token endpoint answers after a network wait, while the other request is waiting too
        await asyncio.sleep(0)
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"access_token": "tok-1", "expires_in": 3600}
        )

    with patch("httpx.AsyncClient.post", new=fake_post):
        assert await asyncio.gather(_get_bot_token(cfg), _get_bot_token(cfg)) == ["tok-1", "tok-1"]
    assert len(forms) == 1


@pytest.mark.parametrize(
    "version,message",
    [((3, 10, 14), "requires Python 3.11 or newer"), ((3, 12, 0), r"pip install 'agno\[msteams\]'")],
)
# The apps package holds the stream, so a partial install is reported by the same guard
@pytest.mark.parametrize("package", ["microsoft_teams.api", "microsoft_teams.apps"])
def test_missing_teams_sdk_import_explains_python_version_or_install(monkeypatch, version, message, package):
    monkeypatch.setitem(sys.modules, package, None)
    monkeypatch.setattr(sys, "version_info", version)
    spec = importlib.util.spec_from_file_location("msteams_helpers_without_sdk", helpers.__file__)
    with pytest.raises(ImportError, match=message):
        spec.loader.exec_module(importlib.util.module_from_spec(spec))


@pytest.mark.parametrize(
    "module",
    [
        "test_msteams_alerts",
        "test_msteams_helpers",
        "test_msteams_router",
        "test_msteams_security",
        "test_msteams_stream",
    ],
)
def test_the_tests_never_read_a_local_env_file(tmp_path, module):
    # The Teams SDK loads a .env from the working directory when it is first imported
    (tmp_path / ".env").write_text("MICROSOFT_APP_ID=from-dotenv\n")
    tests_root = Path(__file__).resolve().parents[3]
    script = (
        "import importlib, os, sys\n"
        f"sys.path.insert(0, {str(tests_root.parent)!r})\n"
        f"importlib.import_module('tests.unit.os.interfaces.{module}')\n"
        "print(os.environ.get('MICROSOFT_APP_ID'), os.environ.get('PYTHON_DOTENV_DISABLED'))\n"
    )
    environment = {key: value for key, value in os.environ.items() if not key.startswith("MICROSOFT_APP")}
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=tmp_path, env=environment, capture_output=True, text=True, check=True
    )
    # Nothing from the file, and the switch that kept it out is gone again
    assert result.stdout.split()[-2:] == ["None", "None"]


def test_log_filters_are_installed_by_the_first_teams_call_not_by_the_import():
    script = (
        "import logging\n"
        "import agno.os.interfaces.msteams\n"
        "from agno.os.interfaces.msteams.helpers import _teams_io\n"
        "print(len(logging.getLogger('httpx2').filters))\n"
        "with _teams_io():\n"
        "    pass\n"
        "print(len(logging.getLogger('httpx2').filters))\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
    assert result.stdout.split() == ["0", "1"]


def test_interface_import_hides_only_the_sdk_import_time_preview_warning():
    script = (
        "import warnings\n"
        "warnings.simplefilter('always')\n"
        "with warnings.catch_warnings(record=True) as caught:\n"
        "    import agno.os.interfaces.msteams\n"
        "from microsoft_teams.common import ExperimentalWarning\n"
        "print(sum(issubclass(w.category, ExperimentalWarning) for w in caught))\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "0"


def test_activity_deduplication_expires_without_refreshing_and_is_bounded():
    tracker = state._ActivityDeduplicator()
    with patch("agno.os.interfaces.msteams.state.time.monotonic", side_effect=[0, 599, 601]):
        assert tracker.is_duplicate("chat", "activity") is False
        assert tracker.is_duplicate("chat", "activity") is True
        assert tracker.is_duplicate("chat", "activity") is False
    tracker = state._ActivityDeduplicator()
    with patch("agno.os.interfaces.msteams.state.time.monotonic", return_value=0):
        for i in range(4097):
            assert tracker.is_duplicate("chat", str(i)) is False
        assert len(tracker._seen) == 4096
        assert tracker.is_duplicate("chat", "4096") is True
        assert tracker.is_duplicate("chat", "0") is False
        assert len(tracker._seen) == 4096


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url,as_image",
    [
        ("http://svc/file.pdf", False),
        ("ftp://svc/file.pdf", False),
        ("file:///file.pdf", False),
        ("data:text/plain,hello", False),
        ("https://[invalid", False),
        ("https://[invalid", True),
    ],
)
async def test_an_unusable_attachment_url_is_unreadable_without_io(url, as_image):
    attachment = {"contentUrl": url, "name": "file.pdf"}
    parsed = ActivityContent(
        text="keep text",
        image_attachments=[attachment] if as_image else [],
        file_attachments=[] if as_image else [attachment],
    )
    with (
        patch("httpx.AsyncClient") as factory,
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock) as token,
    ):
        kwargs, skipped, _ = await download_attachments_async(parsed, _make_config(), service_url="https://svc")
    assert kwargs == {}
    assert skipped == ["image" if as_image else "file.pdf"]
    assert parsed.text == "keep text"
    token.assert_not_called()
    factory.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("destination,downloaded", [("https://other/file.pdf", True), ("http://other/file.pdf", False)])
async def test_attachment_redirect_never_forwards_auth_to_other_origin(destination, downloaded):
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.host == "svc":
            return httpx.Response(302, headers={"Location": destination})
        return httpx.Response(200, content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"})

    factory = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    with (
        patch("httpx.AsyncClient", side_effect=lambda **kwargs: factory(transport=transport, **kwargs)),
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock, return_value="bot-token"),
    ):
        kwargs, skipped, _ = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[{"contentUrl": "https://svc/start", "name": "file.pdf"}]),
            _make_config(),
            service_url="https://svc",
        )
    assert requests[0].headers["Authorization"] == "Bearer bot-token"
    assert len(requests) == (2 if downloaded else 1)
    if downloaded:
        assert "Authorization" not in requests[1].headers
        assert kwargs["files"][0].content == b"%PDF-1.4"
        assert skipped == []
    else:
        assert kwargs == {}
        assert skipped == ["file.pdf"]


_NUMBERED = [str(i) for i in range(1, 1501)]
_LONG_LINES = ["\U00010400" * 1000 + line for line in _NUMBERED[:30]]
_AT_BUDGET = "\U00010400" * 19998


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,expected,parts",
    [
        ("a" * 100001, "a" * 100001, None),
        ("\U0001f4a1" * 50001, "\U0001f4a1" * 50001, None),
        ("line\n" * 21000, "line  \n" * 20999 + "line\n", None),
        ("\n".join(_NUMBERED), "  \n".join(_NUMBERED), None),
        ("\n".join(_LONG_LINES), "  \n".join(_LONG_LINES), None),
        (_AT_BUDGET + "\r\nend", _AT_BUDGET + "  \r\nend", [_AT_BUDGET + "  \r\n", "end"]),
    ],
    ids=["ascii", "astral", "lines", "numbered", "long-lines", "hard-break-at-budget"],
)
async def test_long_text_is_sent_whole_within_the_utf16_budget(text, expected, parts):
    with teams_http() as http:
        await send_teams_message_async("https://svc", "conv", text, _make_config())
    sent = [body["text"] for body in http.bodies]
    assert "".join(sent) == expected
    assert len(sent) >= len(expected.encode("utf-16-le", errors="surrogatepass")) // 80_000 + 1
    assert all(part and len(part.encode("utf-16-le", errors="surrogatepass")) <= 80_000 for part in sent)
    if parts is not None:
        assert sent == parts


@pytest.mark.asyncio
async def test_blank_text_is_not_sent():
    with teams_http() as http:
        for text in ("", "   ", None):
            await send_teams_message_async("https://svc", "conv", text, _make_config())
    assert http.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bot", [{"id": "bot"}, None])
async def test_long_reply_parts_are_sent_in_order_with_reply_metadata(bot):
    text = "a" * 40000 + "b" * 40000 + "c" * 20001
    with teams_http() as http:
        await send_teams_message_async(
            "https://svc/", "conversation", text, _make_config(), reply_to_activity_id="incoming", bot_identity=bot
        )
    assert [(r.method, str(r.url)) for r in http.requests] == [
        ("POST", "https://svc/v3/conversations/conversation/activities")
    ] * 3
    assert all(r.headers["Authorization"] == "Bearer bot-token" for r in http.requests)
    activities = http.bodies
    assert [activity["text"] for activity in activities] == ["a" * 40000, "b" * 40000, "c" * 20001]
    assert all(
        (activity["type"], activity["textFormat"], activity["replyToId"]) == ("message", "markdown", "incoming")
        for activity in activities
    )
    # Without the bot's identity the post carries no `from` at all
    assert all(activity.get("from") == bot for activity in activities)
    with teams_http() as http:
        await typing_indicator_async(
            "https://svc", "conv-1", _make_config(), reply_to_activity_id="incoming", bot_identity=bot
        )
    assert http.bodies == [{"type": "typing", "replyToId": "incoming", **({"from": bot} if bot else {})}]


def _make_config(**overrides) -> MSTeamsConfig:
    base = {
        "app_id": "app-id",
        "app_password": "secret",
        "tenant_id": "tenant-123",
    }
    base.update(overrides)
    return MSTeamsConfig(**base)


_TENANT = "00000000-0000-4000-8000-000000000001"
_ENV = {"MICROSOFT_APP_ID": "env-app", "MICROSOFT_APP_PASSWORD": "env-pwd", "MICROSOFT_APP_TENANT_ID": "env-tenant"}


@pytest.mark.parametrize(
    "args,env,expected",
    [
        ({}, _ENV, ("env-app", "env-pwd", "env-tenant")),
        ({"app_id": "arg-app", "tenant_id": "arg-tenant"}, _ENV, ("arg-app", "env-pwd", "arg-tenant")),
        ({"app_id": " app ", "app_password": " secret ", "tenant_id": f" {_TENANT} "}, {}, ("app", "secret", _TENANT)),
        (
            {},
            {
                "MICROSOFT_APP_ID": " app ",
                "MICROSOFT_APP_PASSWORD": " secret ",
                "MICROSOFT_APP_TENANT_ID": f" {_TENANT} ",
            },
            ("app", "secret", _TENANT),
        ),
    ],
    ids=["environment", "arguments-win", "stripped-arguments", "stripped-environment"],
)
def test_config_takes_arguments_over_environment_and_strips_them(args, env, expected):
    with patch.dict("os.environ", env, clear=True):
        cfg = MSTeamsConfig.init(**args)
    assert (cfg.app_id, cfg.app_password, cfg.tenant_id) == expected
    # Printing or logging the config, or a traceback that captures it, must not show the client secret
    assert expected[1] not in repr(cfg)


_LEGACY_TENANT = (
    "MICROSOFT_APP_TENANT_ID must be your organization's Entra tenant id. "
    "Multi-tenant bot registrations aren't supported."
)


@pytest.mark.parametrize(
    "args,env,error",
    [
        ({"app_password": "secret"}, {}, "MICROSOFT_APP_ID"),
        ({"app_id": "app-id"}, {}, "MICROSOFT_APP_PASSWORD"),
        ({}, {"MICROSOFT_APP_ID": "a", "MICROSOFT_APP_PASSWORD": "b"}, "MICROSOFT_APP_TENANT_ID"),
        # A password without an app id would leave app_id "", which the validator reads as "no credentials"
        (
            {},
            {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true", "MICROSOFT_APP_PASSWORD": "a-real-secret"},
            "MICROSOFT_APP_ID",
        ),
        ({"tenant_id": " BotFramework.COM "}, _ENV, f"^{re.escape(_LEGACY_TENANT)}$"),
        ({}, {**_ENV, "MICROSOFT_APP_TENANT_ID": " BotFramework.COM "}, f"^{re.escape(_LEGACY_TENANT)}$"),
    ],
    ids=["no-app-id", "no-password", "no-tenant", "bypass-with-a-password", "legacy-tenant", "legacy-tenant-env"],
)
def test_config_requires_each_credential_and_an_entra_tenant(args, env, error):
    with patch.dict("os.environ", env, clear=True), pytest.raises(ValueError, match=error):
        MSTeamsConfig.init(**args)


@pytest.mark.asyncio
async def test_bypass_posts_without_auth_or_token_fetch(caplog):
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        cfg = MSTeamsConfig.init()
    assert (cfg.app_id, cfg.app_password, cfg.tenant_id) == ("", "", "")

    with teams_http() as http:
        await send_teams_message_async("https://svc", "personal", "one", cfg)
        await typing_indicator_async("https://svc", "personal", cfg)
    http.token.assert_not_called()
    assert len(http.requests) == 2
    assert all("Authorization" not in request.headers for request in http.requests)
    assert caplog.text.count("Bot Framework JWT check disabled") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "cached,expires_in,expected",
    [(None, 0, "tok-1"), ("cached-tok", 3600, "cached-tok"), ("old-tok", -10, "tok-1")],
    ids=["empty", "fresh", "expired"],
)
async def test_get_bot_token_is_cached_until_it_expires(cached, expires_in, expected):
    cfg = _make_config(tenant_id="tenant-xyz")
    cfg._cached_token = cached
    cfg._token_expires_at = time.time() + expires_in
    forms = []

    async def fake_post(self, url, data=None):
        assert url == "https://login.microsoftonline.com/tenant-xyz/oauth2/v2.0/token"
        forms.append(data)
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"access_token": "tok-1", "expires_in": 3600}
        )

    with patch("httpx.AsyncClient.post", new=fake_post):
        assert await _get_bot_token(cfg) == expected
    assert len(forms) == int(expected == "tok-1")
    if forms:
        assert forms[0]["grant_type"] == "client_credentials"
        assert forms[0]["scope"] == "https://api.botframework.com/.default"
        assert forms[0]["client_id"] == "app-id"
        assert cfg._cached_token == "tok-1"
        assert cfg._token_expires_at > time.time() + 3000


@pytest.mark.parametrize(
    "message,expected",
    [
        # Two trailing spaces, not a bare newline: markdown welds single-newline lines into one paragraph
        ("line1\nline2", "_line1_  \n_line2_"),
        *[(f"{'#' * level} Choose the default database", "**Choose the default database**") for level in range(1, 7)],
        (
            "## Choose the default database\nUse SQLite\nKeep # in text",
            "**Choose the default database**  \n_Use SQLite_  \n_Keep # in text_",
        ),
        ("#hashtag\n####### Not a heading\n\nDone", "_#hashtag_  \n_####### Not a heading_\n\n_Done_"),
        (
            "A field like __init__ or _private_value…\n\nKeep * and \\_ around `__init__ * _private_value`.",
            "_A field like \\_\\_init\\_\\_ or \\_private\\_value…_\n\n"
            "_Keep \\* and \\_ around `__init__ * _private_value`._",
        ),
        # The model's own emphasis still renders inside the italic line; kept markers are written with `*` so they
        # never merge with the line's own `_`
        ("**Comparing options concisely**", "_**Comparing options concisely**_"),
        # A bare word between double underscores reads as a Python name, like `__init__` above, so it stays escaped
        (
            "Pick *one* and _note_ it, then __decide now__ not __main__",
            "_Pick *one* and *note* it, then **decide now** not \\_\\_main\\_\\__",
        ),
        ("_whole line_", "_*whole line*_"),
        ("2 * 3, a*b and **bold `__init__`**", "_2 \\* 3, a\\*b and **bold `__init__`**_"),
    ],
)
@pytest.mark.asyncio
async def test_send_message_italics_formats_headings(message, expected):
    with teams_http() as mock_post:
        await send_teams_message_async("https://svc", "conv", message, _make_config(), italics=True)
    assert len(mock_post.requests) == 1
    assert mock_post.bodies[-1]["text"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("reasoning", [False, True])
async def test_teams_headings_and_structured_markdown(reasoning):
    original = (
        "   ##\tTitle ###\r\n\r\n> ### Quote #\r\n> Continued\r\n\r\n"
        "- #### **Existing** ##\r\n  continuation\r\n\r\n"
        "```txt\r\n- ```\r\n## Still inside the fence\r\n```\r\n\r\n"
        "- ```txt\r\n  ## Code\r\n  ```\r\n\r\n"
        "  - ~~~\r\n    ## Nested code\r\n    ~~~\r\n\r\n"
        "Summary## Title\r\nA field like __init__ or _private_value\r\n\r\n"
        "`code\r\n## still code`\r\n\r\nnext\r\nline"
    )
    expected = (
        original.replace("##\tTitle ###", "**Title**")
        .replace("### Quote #", "**Quote**")
        .replace("#### **Existing** ##", "**Existing**")
    )
    if reasoning:
        expected = expected.replace(
            "Summary## Title\r\nA field like __init__ or _private_value",
            "_Summary## Title_  \r\n_A field like \\_\\_init\\_\\_ or \\_private\\_value_",
        ).replace("next\r\nline", "_next_  \r\n_line_")
    else:
        expected = expected.replace("Summary## Title\r\n", "Summary## Title  \r\n").replace(
            "next\r\nline", "next  \r\nline"
        )
    with teams_http() as post:
        await send_teams_message_async("https://svc", "conv", original, _make_config(), italics=reasoning)
    assert len(post.requests) == 1
    assert post.bodies[-1]["text"] == expected
    if reasoning:
        return
    # Hard breaks go only on plain paragraph lines: tables, lists, code and setext headings keep their shape
    markdown = (
        "# Results #\nfirst\nsecond\n\nnext  \nline\\\nlast\n\n"
        "```text\ncode\nmore code\n```\n~~~\ncode\nmore code\n~~~\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\nA | B\n--- | ---\n1 | 2\n\n| A |\n|---|\n| 1 |\n\n"
        "Heading\n-------\n1. One\n2. Two"
    )
    with teams_http() as post:
        await send_teams_message_async("https://svc", "conv", markdown, _make_config())
    assert [body["text"] for body in post.bodies] == [
        markdown.replace("# Results #", "**Results**  ").replace("first\nsecond", "first  \nsecond")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reasoning,text,expected",
    [
        (False, "beta\n## Next\ngamma", "beta  \n**Next**  \ngamma"),
        (False, "# Title\n## Next\ngamma", "**Title**  \n**Next**  \ngamma"),
        (True, "beta\n## Next\ngamma", "_beta_  \n**Next**  \n_gamma_"),
    ],
    ids=["paragraph", "heading", "reasoning"],
)
async def test_a_line_above_a_bolded_heading_keeps_its_own_line(reasoning, text, expected):
    # A heading sent as bold text no longer starts its own block, so the line above needs a hard break
    with teams_http() as http:
        await send_teams_message_async("https://svc", "conv", text, _make_config(), italics=reasoning)
    assert [body["text"] for body in http.bodies] == [expected]


@pytest.mark.asyncio
async def test_send_message_tags_only_prose_across_two_parts():
    protected = "[@Ann](https://example.com/@Ann) https://example.com/@Ann team@Ann.example `@Ann`"
    line = f"Hi @Ann and @Ann. {protected}"
    with teams_http() as post:
        await send_teams_message_async(
            "https://svc", "conv", line + "\n\n" + "x" * 39985 + " @Ann", _make_config(), mention_ids={"Ann": "u"}
        )
        first, second = post.bodies
        entity = {"type": "mention", "text": "<at>Ann</at>", "mentioned": {"id": "u", "name": "Ann"}}
        assert first["entities"] == second["entities"] == [entity]
        assert first["text"] == f"Hi <at>Ann</at> and <at>Ann</at>. {protected}\n\n"
        assert second["text"].endswith(" <at>Ann</at>")
        post.requests.clear()
        await send_teams_message_async(
            "https://svc", "conv", "Hi @Ann", _make_config(), italics=True, mention_ids={"Ann": "u"}
        )
    payload = post.bodies[-1]
    assert payload["text"] == "_Hi @Ann_"
    assert "entities" not in payload


@pytest.mark.asyncio
async def test_send_message_coerces_pydantic_model():
    class Payload(BaseModel):
        answer: str

    cfg = _make_config()
    with teams_http() as mock_post:
        await send_teams_message_async("https://svc", "conv", Payload(answer="42"), cfg)
    activity = mock_post.bodies[-1]
    assert '"answer": "42"' in activity["text"]


def test_conversation_ref_is_built_and_read_back_only_when_complete():
    ref = build_conversation_ref("https://svc", "conv-1", {"id": "28:bot", "name": "Bot"})
    assert ref == {
        "service_url": "https://svc",
        "conversation_id": "conv-1",
        "bot_identity": {"id": "28:bot", "name": "Bot"},
    }
    assert build_conversation_ref("https://svc", "conv-1", None)["bot_identity"] is None
    assert extract_conversation_ref({"session_state": {"foo": "bar"}, "msteams_conversation_ref": ref}) == ref
    for data in (
        None,
        {},
        {"unrelated": "value"},
        {"msteams_conversation_ref": {"conversation_id": "conv-1"}},
        {"msteams_conversation_ref": {"service_url": "https://svc"}},
        {"msteams_conversation_ref": "garbage"},
    ):
        assert extract_conversation_ref(data) is None
    # Merging keeps the session's other keys, copies rather than mutates, and replaces an older reference
    existing = {"session_state": {"foo": "bar"}, "images": ["x.png"]}
    merged = merge_conversation_ref(existing, ref)
    assert "msteams_conversation_ref" not in existing
    assert merged == {**existing, "msteams_conversation_ref": ref}
    assert merge_conversation_ref(None, ref) == {"msteams_conversation_ref": ref}
    newer = build_conversation_ref("https://new-svc", "new-conv", {"id": "28:bot"})
    assert merge_conversation_ref(merged, newer)["msteams_conversation_ref"] == newer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url,download_url,authorized",
    [
        ("https://svc/amer/file", None, True),
        ("https://SVC/amer/v3/file", None, True),
        ("https://other/amer/file", None, False),
        ("https://svc/amer/file", "https://svc/amer/preauthorized", False),
        ("https://svc/amer/file", " ", True),
        # The SDK's own check: the service URL's scheme, host and port, and a path under the service URL's path
        ("https://svc:8443/amer/file", None, False),
        ("https://svc/emea/file", None, False),
        ("https://svc/americas/file", None, False),
        ("https://svc/amer/../emea/file", None, False),
        ("https://svc/amer/%2e%2e/emea/file", None, False),
    ],
)
async def test_attachment_token_only_for_the_service_url(url, download_url, authorized):
    cfg = _make_config()
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"})

    att = {"contentUrl": url, "name": "report.pdf"}
    if download_url:
        att["content"] = {"downloadUrl": download_url}
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with (
        patch("httpx.AsyncClient", return_value=client),
        patch(
            "agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock, return_value="bot-token"
        ) as token,
    ):
        kwargs, skipped, _ = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[att]), cfg, service_url="https://svc/amer/"
        )
    assert not skipped
    assert kwargs["files"][0].content == b"%PDF-1.4"
    assert (seen[0].headers.get("Authorization") == "Bearer bot-token") == authorized
    assert token.await_count == int(authorized)
    assert seen[0].url == httpx.URL((download_url or "").strip() or url)


@pytest.mark.asyncio
@pytest.mark.parametrize("with_length", [False, True])
async def test_attachment_size_cap(with_length):
    chunks_read = []

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            for data in [b"123", b"456", b"789"]:
                chunks_read.append(data)
                yield data

    headers = {"Content-Type": "application/pdf"}
    if with_length:
        headers["Content-Length"] = "9"
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=Body(), headers=headers))
    )
    parsed = ActivityContent(text="still here", file_attachments=[{"name": "report.pdf", "contentUrl": "https://ex/f"}])
    with patch("httpx.AsyncClient", return_value=client):
        kwargs, skipped, _ = await download_attachments_async(parsed, _make_config(), max_file_size=5)
    assert kwargs == {}
    assert skipped == ["report.pdf (too large)"]
    assert parsed.text == "still here"
    assert len(chunks_read) == (0 if with_length else 2)
    assert client.is_closed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mime,name,field",
    [
        # A paperclip image arrives as a file; File's allowlist has no image types, but it is still an image
        ("application/octet-stream", "photo.png", "images"),
        ("image/png", "photo.png", "images"),
        ("application/octet-stream", "report.pdf", "files"),
        (None, "report.pdf", "files"),
        ("application/zip", "archive.zip", None),
        ("application/x-zip-compressed", "archive.zip", None),
        ("application/x-zip", "archive.zip", None),
        # Outside the allowlist, or with no type at all: the model would re-derive it and the provider reject the run
        ("video/mp4", "clip.mp4", None),
        (None, "report.bin", None),
    ],
)
async def test_attachment_type_resolution(mime, name, field):
    parsed = ActivityContent(text="keep text", file_attachments=[{"name": name, "contentUrl": "https://ex/file"}])
    with patch(
        "agno.os.interfaces.msteams.helpers._download_attachment",
        new_callable=AsyncMock,
        return_value=(b"%PDF-1.4" if name.endswith(".pdf") else b"content", mime),
    ):
        kwargs, skipped, _ = await download_attachments_async(parsed, _make_config())
    assert parsed.text == "keep text"
    if field:
        assert skipped == []
        assert list(kwargs) == [field]
        assert len(kwargs[field]) == 1
        assert kwargs[field][0].content == (b"%PDF-1.4" if field == "files" else b"content")
        assert kwargs[field][0].mime_type == ("application/pdf" if field == "files" else "image/png")
    else:
        assert kwargs == {}
        assert skipped == [name]


@pytest.mark.asyncio
@pytest.mark.parametrize("as_image", [False, True])
async def test_an_html_page_served_as_octet_stream_is_never_a_file(as_image):
    # A sign-in or error page can come back in place of the file, under a generic content type
    page = b"\xef\xbb\xbf  <!DOCTYPE html><html><body>Sign in</body></html>"
    attachment = (
        {"contentType": "image/png", "contentUrl": "https://ex/image"}
        if as_image
        else {
            "name": "notes.txt",
            "contentUrl": "https://ex/file",
        }
    )
    parsed = ActivityContent(
        text="keep text",
        image_attachments=[attachment] if as_image else [],
        file_attachments=[] if as_image else [attachment],
    )
    with patch(
        "agno.os.interfaces.msteams.helpers._download_attachment",
        new_callable=AsyncMock,
        return_value=(page, "application/octet-stream"),
    ):
        kwargs, skipped, _ = await download_attachments_async(parsed, _make_config())
    assert kwargs == {}
    assert skipped == ["image" if as_image else "notes.txt"]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["403-json", None])
@pytest.mark.parametrize("name", ["report.pdf", "https://example.com/doc?sig=SECRET123"])
async def test_failed_download_logs_no_url_name_or_exception_text(status, name, caplog):
    url = "https://private-tenant.example/user@example.com/report.pdf?tempauth=SECRET123"

    class ErrorBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":{"code":"private-principal-id","message":"user@example.com ?tempauth=SECRET"}}'

    def handle(request):
        if status == "invalid-url":
            raise httpx.InvalidURL(f"Invalid URL: {url}")
        if status == "403-json":
            return httpx.Response(403, headers={"Content-Type": "application/json"}, stream=ErrorBody())
        if status:
            return httpx.Response(status)
        raise httpx.ReadError(f"Failed at {url}", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with patch("httpx.AsyncClient", return_value=client):
        kwargs, skipped, _ = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[{"name": name, "contentUrl": url}]), _make_config()
        )
    assert kwargs == {}
    # The user is told which file; the log never names it
    assert skipped == [name]
    error_class = "InvalidURL" if status == "invalid-url" else "HTTPStatusError" if status else "ReadError"
    assert error_class in caplog.text
    if status in (403, "403-json"):
        assert "GET status=403" in caplog.text
    for private in (name, url, "private-tenant.example", "private-principal-id", "user@example.com", "SECRET"):
        assert private not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "declared,content,mime,expected",
    [
        ("image/*", b"\x89PNG\r\n\x1a\n0000", "application/octet-stream", "image/png"),
        ("image/*", b"\xff\xd8\xff000000000", "image/png", "image/jpeg"),
        ("image/*", b"GIF89a000000", "image/*", "image/gif"),
        ("image/*", b"RIFF0000WEBP", None, "image/webp"),
        ("image/*", b"unknown", "image/png", "image/png"),
        ("image/*", b"unknown", "image/*", None),
        ("image/*", b"unknown", "application/octet-stream", None),
        # Teams serves its attachment CDN as octet-stream; the activity's own concrete type wins
        ("image/png", b"pngbytes", "application/octet-stream", "image/png"),
    ],
)
async def test_pasted_image_gets_a_concrete_mime_or_is_skipped(declared, content, mime, expected):
    parsed = ActivityContent(
        text="see image", image_attachments=[{"contentType": declared, "contentUrl": "https://svc/image"}]
    )
    with patch("agno.os.interfaces.msteams.helpers._download_attachment", return_value=(content, mime)):
        kwargs, skipped, _ = await download_attachments_async(parsed, _make_config())
    if expected is None:
        assert kwargs == {}
        assert skipped == ["image"]
    else:
        assert kwargs["images"][0].mime_type == expected
        assert skipped == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["json", "unsafe-code", "text", "transport", "unauthorized"])
async def test_connector_errors_surface_and_log_safe_diagnostics(failure, caplog):
    secret_url = "https://example.com/doc?tempauth=SECRET123"
    user_id = "user@example.com"

    def handle(request):
        if failure == "transport":
            raise httpx2.ReadError(secret_url, request=request)
        if failure in ("json", "unsafe-code"):
            code = "BadArgument" if failure == "json" else secret_url
            return httpx2.Response(403, json={"error": {"code": code, "message": secret_url}})
        return httpx2.Response(401 if failure == "unauthorized" else 403, text=secret_url)

    with teams_http(handle) as http:
        http.token.return_value = "TOKEN123"
        with pytest.raises(httpx2.HTTPError):
            await send_teams_message_async(f"https://svc/{user_id}", "c", secret_url, _make_config())
    assert len(http.requests) == 1
    assert "POST" in caplog.text and "host=svc" not in caplog.text
    assert user_id not in caplog.text
    assert "tempauth" not in caplog.text
    assert all(not record.exc_info for record in caplog.records)
    assert secret_url not in caplog.text
    assert "SECRET123" not in caplog.text
    assert "TOKEN123" not in caplog.text
    if failure == "transport":
        assert "ReadError" in caplog.text
    else:
        # Teams' own error code says why, when it is a plain code and not free text
        code = "BadArgument" if failure == "json" else "unknown"
        assert f"status={401 if failure == 'unauthorized' else 403}, code={code}" in caplog.text


@pytest.mark.asyncio
async def test_teams_io_keeps_ids_text_and_urls_out_of_sdk_and_http_logs(caplog):
    caplog.set_level(logging.DEBUG)
    service_url = "https://SENTINEL-HOST.example/emea"
    identity = {"id": "28:SENTINEL-BOT", "name": "SENTINEL-NAME"}
    with (
        teams_http(httpx2.Response(429, headers={"Retry-After": "0"}), 201, 500) as http,
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        await send_teams_message_async(
            service_url, "19:SENTINEL-CONV", "SENTINEL-TEXT", _make_config(), "SENTINEL-ACTIVITY", bot_identity=identity
        )
        await typing_indicator_async(service_url, "19:SENTINEL-CONV", _make_config(), "SENTINEL-ACTIVITY", identity)
    logging.getLogger("httpx2").info("model provider request")

    assert len(http.requests) == 3
    # A failed typing indicator is one warning, not also a failed-post error
    assert caplog.text.count("MSTeams: typing indicator failed (non-fatal): HTTPStatusError: POST status=500") == 1
    assert "MSTeams: activity post failed" not in caplog.text
    assert "SENTINEL" not in caplog.text
    # Only Teams calls are quiet: the same loggers still serve model providers in this process
    assert "model provider request" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "proactive,statuses,retry_after,delays",
    [
        (False, [429, 200], "2", [2]),
        (False, [412, 200], "Thu, 01 Jan 1970 00:16:44 GMT", [4]),
        (False, [429], "31", []),
        (False, [429, 429, 429, 429], "invalid", [1, 2, 4]),
        (False, [502], "2", []),
        (False, [None], None, []),
        (True, [502, 504, 200], None, [1, 2]),
        (True, [504, 502, 504, 502], None, [1, 2, 4]),
        (True, [503], None, []),
    ],
)
async def test_connector_retry_is_bounded(proactive, statuses, retry_after, delays):
    def reply(status):
        def handle(request):
            if status is None:
                raise httpx2.ReadTimeout("timeout", request=request)
            return httpx2.Response(status, headers={"Retry-After": retry_after} if retry_after is not None else {})

        return handle

    with (
        teams_http(*map(reply, statuses)) as http,
        patch("agno.os.interfaces.msteams.helpers.time.time", return_value=1000),
        patch("random.uniform", return_value=0),
        patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        cfg = MSTeamsConfig(app_id="", app_password="", tenant_id="")
        if statuses[-1] == 200:
            await send_teams_message_async("https://svc", "chat", "hello", cfg, proactive=proactive)
        else:
            with pytest.raises(httpx2.HTTPError):
                await send_teams_message_async("https://svc", "chat", "hello", cfg, proactive=proactive)
    assert len(http.requests) == len(statuses)
    assert [call.args[0] for call in sleep.await_args_list] == delays


def _dropped(error):
    def handle(request):
        raise error("connection dropped", request=request)

    return handle


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error,retried",
    [
        (httpx2.ConnectError, True),
        (httpx2.ConnectTimeout, True),
        (httpx2.PoolTimeout, True),
        (httpx2.ReadError, False),
        (httpx2.ReadTimeout, False),
        (httpx2.RemoteProtocolError, False),
    ],
)
@pytest.mark.parametrize("call", ["reply", "typing"])
async def test_a_request_that_never_reached_teams_is_retried_once(error, retried, call):
    # Only an error before the request left can be retried without risking a second copy in Teams
    with teams_http(_dropped(error), 201) as http, patch("asyncio.sleep", new_callable=AsyncMock):
        if call == "typing":
            await typing_indicator_async("https://svc", "conv", _make_config())
        elif retried:
            await send_teams_message_async("https://svc", "conv", "hello", _make_config(), retry=False)
        else:
            with pytest.raises(error):
                await send_teams_message_async("https://svc", "conv", "hello", _make_config(), retry=False)
    assert len(http.requests) == (2 if retried else 1)


@pytest.mark.asyncio
async def test_a_connection_that_fails_twice_is_not_retried_again():
    with (
        teams_http(_dropped(httpx2.ConnectError), _dropped(httpx2.ConnectError), 201) as http,
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        with pytest.raises(httpx2.ConnectError):
            await send_teams_message_async("https://svc", "conv", "hello", _make_config())
    assert len(http.requests) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b"", b"{not json", b"[" * 100_000])
async def test_reply_with_an_unreadable_success_body_counts_as_delivered(body):
    with teams_http(httpx2.Response(200, content=body)) as http:
        await send_teams_message_async("https://svc", "conv-1", "hello", _make_config())
    assert len(http.requests) == 1


# === MSTeamsConfig tenant env override ===


# === Sender authorization: the roster lookup and its cache ===

ROSTER = {
    "id": "29:sender",
    "aadObjectId": "object-1",
    "tenantId": "tenant-123",
    "userRole": "user",
    "userPrincipalName": "sentinel-upn@example.com",
    "name": "Sender",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["429-then-ok", "404", "bad-json", "timeout"])
async def test_get_member(mode, caplog):
    def timeout(request):
        raise httpx2.ReadTimeout("timed out at https://svc/private-path", request=request)

    script = {
        "429-then-ok": [httpx2.Response(429, headers={"Retry-After": "0"}), httpx2.Response(200, json=ROSTER)],
        "404": [httpx2.Response(404, json={"error": {"message": "sentinel-upn@example.com"}})],
        "bad-json": [httpx2.Response(200, content=b"{not json")],
        "timeout": [timeout],
    }[mode]
    with debug_logs(caplog), teams_http(*script) as http:
        member = await helpers.get_member("https://svc", "conv-1", "29:sender", _make_config())
    assert (member is not None) == (mode == "429-then-ok")
    if member is not None:
        assert member.id == "29:sender" and member.aad_object_id == "object-1"
    assert len(http.requests) == (2 if mode == "429-then-ok" else 1)
    for request in http.requests:
        assert request.method == "GET"
        assert request.url.path == "/v3/conversations/conv-1/members/29:sender"
        assert request.headers["Authorization"] == "Bearer bot-token"
    if member is None:
        assert "MSTeams: member lookup failed" in caplog.text
    for private in ("29:sender", "conv-1", "object-1", "sentinel-upn", "private-path", "https://svc"):
        assert private not in caplog.text


def test_member_cache_expires_and_evicts_oldest():
    from microsoft_teams.api.models import TeamsChannelAccount

    member = TeamsChannelAccount.model_validate(ROSTER)
    cache = state._MemberCache()
    key = ("https://svc", "conv", "29:sender")
    with patch("agno.os.interfaces.msteams.state.time.monotonic", side_effect=[0, 599, 600]):
        cache.set(key, member)
        assert cache.get(key) is member
        assert cache.get(key) is None
    with patch("agno.os.interfaces.msteams.state.time.monotonic", return_value=0):
        for i in range(4097):
            cache.set(("https://svc", "conv", str(i)), member)
        assert cache.get(("https://svc", "conv", "0")) is None
        assert cache.get(("https://svc", "conv", "4096")) is member


# === Images a run produced ===


def png(width: int = 2, height: int = 2) -> bytes:
    from struct import pack
    from zlib import compress, crc32

    def chunk(kind: bytes, data: bytes) -> bytes:
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))

    header = pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", compress(b"\x00" * 7)) + chunk(b"IEND", b"")


def _jpeg(width: int = 2, height: int = 2) -> bytes:
    from struct import pack

    frame = b"\xff\xc0" + pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    scan = b"\xff\xda" + pack(">HB", 8, 1) + b"\x01\x00\x00\x3f\x00"
    return b"\xff\xd8" + frame + scan + b"\x12\x34\xff\xd9"


def _gif(frames: int = 1) -> bytes:
    from struct import pack

    frame = b"\x2c" + pack("<HHHHB", 0, 0, 2, 2, 0) + b"\x02\x02\x4c\x01\x00"
    return b"GIF89a" + pack("<HHBBB", 2, 2, 0, 0, 0) + frame * frames + b"\x3b"


def data_uri(mime: str, data: bytes) -> str:
    from base64 import b64encode

    return f"data:{mime};base64,{b64encode(data).decode('ascii')}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    ["jpeg", "gif", "https-link", "too-wide", "animated-gif", "truncated", "file-over-1mb", "http-link"],
)
async def test_images_to_attachments(case, tmp_path):
    from agno.media import Image

    path = tmp_path / "image.png"
    path.write_bytes(png() if case != "file-over-1mb" else png() + b"\x00" * 2_000_000)
    image = {
        "jpeg": Image(content=_jpeg()),
        "gif": Image(content=_gif()),
        "https-link": Image(url="https://example.com/chart.jpg"),
        "too-wide": Image(content=png(1500, 10)),
        "animated-gif": Image(content=_gif(frames=2)),
        "truncated": Image(content=png()[:-6]),
        "file-over-1mb": Image(filepath=str(path)),
        "http-link": Image(url="http://example.com/chart.png"),
    }[case]
    expected = {
        "jpeg": data_uri("image/jpeg", _jpeg()),
        "gif": data_uri("image/gif", _gif()),
        "https-link": "https://example.com/chart.jpg",
    }.get(case)
    reads: list = []
    real_read = helpers._read_image_file

    def read(filepath):
        data = real_read(filepath)
        reads.append(len(data))
        return data

    with patch.object(helpers, "_read_image_file", side_effect=read):
        attachments, skipped = await helpers.images_to_attachments([image], set(), allow_filepath=True)
    assert [attachment.content_url for attachment in attachments] == ([expected] if expected else [])
    assert skipped == int(expected is None)
    if expected:
        content_type = {"jpeg": "image/jpeg", "https-link": "image/jpeg", "gif": "image/gif"}[case]
        assert (attachments[0].content_type, attachments[0].name) == (content_type, "image")
    # A large file is read only up to the limit
    assert reads == {"file-over-1mb": [1024 * 1024 + 1]}.get(case, [])


def test_plan_activities():
    from microsoft_teams.api import Attachment

    def link(size: int) -> Attachment:
        # A URL of `size` UTF-16 bytes
        return Attachment(content_type="image/png", content_url="https://e/" + "a" * (size // 2 - 10), name="image")

    def inline(n: int) -> Attachment:
        return Attachment(
            content_type="image/png", content_url=data_uri("image/png", bytes([n]) * 50_000), name="image"
        )

    near_limit = "x" * 39_990
    # Links fit the 80,000-byte text budget with the text, or move to an attachment-only message after it
    assert helpers.plan_activities([near_limit], [link(100)]) == [(near_limit, []), ("", [link(100)])]
    assert helpers.plan_activities(["hi"], [link(100)]) == [("hi", [link(100)])]
    # Inline images do not count against the text budget, ten to a message
    images = [inline(n) for n in range(12)]
    assert helpers.plan_activities(["hi"], images) == [("hi", images[:10]), ("", images[10:])]
    assert helpers.plan_activities([], images[:3]) == [("", images[:3])]
