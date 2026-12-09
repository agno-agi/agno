import time
from unittest.mock import AsyncMock, patch

import pytest

from agno.os.interfaces.msteams.helpers import (
    ActivityContent,
    MSTeamsConfig,
    _clean_mention_text,
    _get_bot_token,
    _post_activity,
    _reply_endpoint,
    build_conversation_ref,
    download_attachments_async,
    extract_activity_content,
    extract_conversation_ref,
    merge_conversation_ref,
    send_teams_message_async,
    typing_indicator_async,
)


def test_activity_deduplication_expires_without_refreshing_duplicate_ttl():
    from agno.os.interfaces.msteams import helpers

    tracker = helpers._ActivityDeduplicator()
    with patch("agno.os.interfaces.msteams.helpers.time.monotonic", side_effect=[0, 599, 601]):
        assert tracker.is_duplicate("chat", "activity") is False
        assert tracker.is_duplicate("chat", "activity") is True
        assert tracker.is_duplicate("chat", "activity") is False


def test_activity_deduplication_is_bounded():
    from agno.os.interfaces.msteams import helpers

    tracker = helpers._ActivityDeduplicator()
    with patch("agno.os.interfaces.msteams.helpers.time.monotonic", return_value=0):
        for i in range(4097):
            assert tracker.is_duplicate("chat", str(i)) is False
        assert len(tracker._seen) == 4096
        assert tracker.is_duplicate("chat", "4096") is True
        assert tracker.is_duplicate("chat", "0") is False
        assert len(tracker._seen) == 4096


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url", ["http://svc/file.pdf", "ftp://svc/file.pdf", "file:///file.pdf", "data:text/plain,hello"]
)
async def test_non_https_attachment_is_unreadable_without_io(url):
    import httpx

    parsed = extract_activity_content(
        {"type": "message", "text": "keep text", "attachments": [{"contentUrl": url, "name": "file.pdf"}]}
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"pdf"))
    client = httpx.AsyncClient(transport=transport)
    try:
        with (
            patch("httpx.AsyncClient", return_value=client) as factory,
            patch("agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock) as token,
        ):
            kwargs, skipped = await download_attachments_async(parsed, _make_config(), service_url="https://svc")
        assert kwargs == {}
        assert skipped == ["file.pdf"]
        assert parsed.text == "keep text"
        token.assert_not_called()
        factory.assert_not_called()
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("destination,downloaded", [("https://other/file.pdf", True), ("http://other/file.pdf", False)])
async def test_attachment_redirect_never_forwards_auth_to_other_origin(destination, downloaded):
    import httpx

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
        kwargs, skipped = await download_attachments_async(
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


@pytest.mark.parametrize("field", ["recipient", "attachments", "entities"])
@pytest.mark.parametrize("value", ["bad", 12, [None, "bad"]])
def test_content_parser_ignores_wrongly_typed_nested_fields(field, value):
    activity = {"type": "message", "text": "keep text", "recipient": {"id": "bot", "name": "Bot"}, field: value}
    assert extract_activity_content(activity).text == "keep text"


@pytest.mark.parametrize(
    "text", ["a" * 100001, "\U0001f4a1" * 50001, "line\n" * 21000], ids=["ascii", "astral", "lines"]
)
def test_split_message_preserves_text_within_utf16_limit(text):
    from agno.os.interfaces.msteams import helpers

    parts = helpers._split_message(text)
    assert "".join(parts) == text
    assert len(parts) >= 3
    assert all(part and len(part.encode("utf-16-le")) <= 80_000 for part in parts)


def test_split_message_prefers_line_breaks():
    from agno.os.interfaces.msteams import helpers

    first_line = "a" * 39990 + "\n"
    assert helpers._split_message(first_line + "b" * 20000) == [first_line, "b" * 20000]
    assert helpers._split_message("") == []
    with pytest.raises(ValueError):
        helpers._split_message("text", limit_bytes=0)


@pytest.mark.asyncio
async def test_long_reply_parts_are_sent_in_order_with_reply_metadata():
    text = "a" * 40000 + "b" * 40000 + "c" * 20001
    bot = {"id": "bot"}
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async(
            "https://svc", "conversation", text, _make_config(), reply_to_activity_id="incoming", bot_identity=bot
        )
    assert post.await_count == 3
    activities = [call.args[2] for call in post.call_args_list]
    assert [activity["text"] for activity in activities] == ["a" * 40000, "b" * 40000, "c" * 20001]
    assert all(activity["from"] == bot and activity["replyToId"] == "incoming" for activity in activities)
    assert all(len(activity["text"].encode("utf-16-le")) <= 80_000 for activity in activities)


@pytest.mark.asyncio
@pytest.mark.parametrize("as_image", [False, True])
async def test_malformed_attachment_url_keeps_message_text(as_image):
    attachment = {"contentUrl": "https://[invalid", "name": "file.pdf"}
    parsed = ActivityContent(
        text="keep text",
        image_attachments=[attachment] if as_image else [],
        file_attachments=[] if as_image else [attachment],
    )
    kwargs, skipped = await download_attachments_async(parsed, _make_config(), service_url="https://svc")
    assert kwargs == {}
    assert skipped == ["image" if as_image else "file.pdf"]
    assert parsed.text == "keep text"


def _make_config(**overrides) -> MSTeamsConfig:
    base = {
        "app_id": "app-id",
        "app_password": "secret",
        "tenant_id": "tenant-123",
    }
    base.update(overrides)
    return MSTeamsConfig(**base)


# === MSTeamsConfig.init env-var handling ===


def test_config_init_from_env_vars():
    with patch.dict(
        "os.environ",
        {
            "MICROSOFT_APP_ID": "env-app",
            "MICROSOFT_APP_PASSWORD": "env-pwd",
            "MICROSOFT_APP_TENANT_ID": "tenant-123",
        },
        clear=True,
    ):
        cfg = MSTeamsConfig.init()
    assert cfg.app_id == "env-app"
    assert cfg.app_password == "env-pwd"
    assert cfg.tenant_id == "tenant-123"


def test_config_init_arg_overrides_env():
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_ID": "env-app", "MICROSOFT_APP_PASSWORD": "env-pwd", "MICROSOFT_APP_TENANT_ID": "tenant"},
        clear=True,
    ):
        cfg = MSTeamsConfig.init(app_id="arg-app")
    assert cfg.app_id == "arg-app"


def test_config_init_missing_app_id_raises():
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ValueError, match="MICROSOFT_APP_ID"):
            MSTeamsConfig.init(app_password="secret")


def test_config_init_missing_password_raises():
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ValueError, match="MICROSOFT_APP_PASSWORD"):
            MSTeamsConfig.init(app_id="app-id")


def test_dev_bypass_requires_both_credentials_absent():
    """A password without an app id would leave app_id="", which the validator
    reads as "no credentials" and bypasses."""
    with patch.dict(
        "os.environ",
        {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true", "MICROSOFT_APP_PASSWORD": "a-real-secret"},
        clear=True,
    ):
        with pytest.raises(ValueError, match="MICROSOFT_APP_ID"):
            MSTeamsConfig.init()


def test_dev_bypass_allows_a_fully_credential_free_config():
    """The genuine dev shape -- neither credential set -- still builds."""
    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        cfg = MSTeamsConfig.init()
    assert cfg.app_id == ""
    assert cfg.app_password == ""
    assert cfg.tenant_id == ""


def test_config_requires_explicit_tenant():
    with patch.dict("os.environ", {"MICROSOFT_APP_ID": "a", "MICROSOFT_APP_PASSWORD": "b"}, clear=True):
        with pytest.raises(ValueError, match="MICROSOFT_APP_TENANT_ID"):
            MSTeamsConfig.init()


@pytest.mark.parametrize("from_env", [False, True], ids=["argument", "environment"])
def test_config_rejects_legacy_tenant(from_env: bool) -> None:
    tenant = " BotFramework.COM "
    env = {"MICROSOFT_APP_ID": "app-id", "MICROSOFT_APP_PASSWORD": "secret"}
    if from_env:
        env["MICROSOFT_APP_TENANT_ID"] = tenant

    with patch.dict("os.environ", env, clear=True), pytest.raises(ValueError) as exc:
        MSTeamsConfig.init(tenant_id=None if from_env else tenant)

    assert str(exc.value) == (
        "MICROSOFT_APP_TENANT_ID must be your organization's Entra tenant id. "
        "Multi-tenant bot registrations aren't supported."
    )


@pytest.mark.parametrize("from_env", [False, True])
def test_config_strips_credentials_and_tenant(from_env):
    tenant = "00000000-0000-4000-8000-000000000001"
    values = {"app_id": " app ", "app_password": " secret ", "tenant_id": f" {tenant} "}
    env = (
        {
            "MICROSOFT_APP_ID": values["app_id"],
            "MICROSOFT_APP_PASSWORD": values["app_password"],
            "MICROSOFT_APP_TENANT_ID": values["tenant_id"],
        }
        if from_env
        else {}
    )
    with patch.dict("os.environ", env, clear=True):
        cfg = MSTeamsConfig.init(**({} if from_env else values))
    assert (cfg.app_id, cfg.app_password, cfg.tenant_id) == ("app", "secret", tenant)


@pytest.mark.asyncio
async def test_bypass_posts_without_auth_or_token_fetch(caplog):
    import httpx

    with patch.dict("os.environ", {"MICROSOFT_APP_SKIP_JWT_VALIDATION": "true"}, clear=True):
        cfg = MSTeamsConfig.init()
    seen = []

    async def post(self, url, headers, json):
        seen.append(headers)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"id": "reply"})

    with (
        patch("httpx.AsyncClient.post", new=post),
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock) as token,
    ):
        await _post_activity("https://svc", "personal", {"type": "message"}, cfg)
        await _post_activity("https://svc", "personal", {"type": "message"}, cfg)
    token.assert_not_called()
    assert len(seen) == 2
    assert all("Authorization" not in headers for headers in seen)
    assert caplog.text.count("Bot Framework JWT check disabled") == 1


def test_token_url_uses_tenant():
    cfg = _make_config(tenant_id="tenant-xyz")
    assert cfg.token_url() == "https://login.microsoftonline.com/tenant-xyz/oauth2/v2.0/token"


# === _get_bot_token cache behaviour ===


@pytest.mark.asyncio
async def test_get_bot_token_fetches_and_caches():
    cfg = _make_config()

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"access_token": "tok-1", "expires_in": 3600}

    async def fake_post(self, url, data=None):
        assert data["grant_type"] == "client_credentials"
        assert data["scope"] == "https://api.botframework.com/.default"
        assert data["client_id"] == "app-id"
        return FakeResp()

    with patch("httpx.AsyncClient.post", new=fake_post):
        tok = await _get_bot_token(cfg)
    assert tok == "tok-1"
    assert cfg._cached_token == "tok-1"
    assert cfg._token_expires_at > time.time() + 3000


@pytest.mark.asyncio
async def test_get_bot_token_returns_cached_when_fresh():
    cfg = _make_config()
    cfg._cached_token = "cached-tok"
    cfg._token_expires_at = time.time() + 3600

    async def _should_not_be_called(*a, **kw):
        raise AssertionError("Cached token should have been returned")

    with patch("httpx.AsyncClient.post", new=_should_not_be_called):
        tok = await _get_bot_token(cfg)
    assert tok == "cached-tok"


@pytest.mark.asyncio
async def test_get_bot_token_refetches_when_expired():
    cfg = _make_config()
    cfg._cached_token = "old-tok"
    cfg._token_expires_at = time.time() - 10  # expired

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"access_token": "new-tok", "expires_in": 3600}

    async def fake_post(self, url, data=None):
        return FakeResp()

    with patch("httpx.AsyncClient.post", new=fake_post):
        tok = await _get_bot_token(cfg)
    assert tok == "new-tok"


@pytest.mark.asyncio
async def test_get_bot_token_raises_on_missing_access_token():
    cfg = _make_config()

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"error": "unauthorized_client"}

    async def fake_post(self, url, data=None):
        return FakeResp()

    with patch("httpx.AsyncClient.post", new=fake_post):
        with pytest.raises(RuntimeError, match="missing access_token"):
            await _get_bot_token(cfg)


# === _reply_endpoint URL construction ===


def test_reply_endpoint_strips_trailing_slash():
    url = _reply_endpoint("https://smba.trafficmanager.net/emea/", "conv-1")
    assert url == "https://smba.trafficmanager.net/emea/v3/conversations/conv-1/activities"


def test_reply_endpoint_with_activity_id():
    url = _reply_endpoint("https://smba.example.com", "conv-1", "act-42")
    assert url == "https://smba.example.com/v3/conversations/conv-1/activities/act-42"


# === extract_activity_content ===


def test_extract_content_plain_text():
    activity = {"type": "message", "text": "hello bot"}
    parsed = extract_activity_content(activity)
    assert parsed is not None
    assert parsed.text == "hello bot"
    assert parsed.image_attachments == []
    assert parsed.file_attachments == []


@pytest.mark.parametrize(
    "text,expected",
    [
        ("<at>Agno Test Bot</at> repeat my message back exactly", "repeat my message back exactly"),
        ("hello  <at>Agno Test Bot</at>  @everyone\nfrom me", "hello @everyone\nfrom me"),
        ("hello <at>Agno Test Bot</at>", "hello"),
    ],
    ids=["start", "middle", "end"],
)
def test_extract_content_drops_own_bot_mention(text, expected):
    activity = {
        "type": "message",
        "text": text,
        "recipient": {"id": "bot", "name": "Agno Bot"},
        "entities": [{"type": "mention", "text": "<at>Agno Test Bot</at>", "mentioned": {"id": "bot"}}],
    }
    parsed = extract_activity_content(activity)
    assert parsed is not None
    assert parsed.text == expected


def test_extract_content_ignores_non_message_activity():
    assert extract_activity_content({"type": "typing"}) is None
    assert extract_activity_content({"type": "conversationUpdate"}) is None


def test_extract_content_separates_image_and_file_attachments():
    activity = {
        "type": "message",
        "text": "see attached",
        "attachments": [
            {"contentType": "image/png", "contentUrl": "https://ex/image.png"},
            {"contentType": "application/pdf", "contentUrl": "https://ex/report.pdf"},
            {"contentType": "text/html", "content": "<div/>"},  # no contentUrl → dropped
        ],
    }
    parsed = extract_activity_content(activity)
    assert parsed is not None
    assert len(parsed.image_attachments) == 1
    assert parsed.image_attachments[0]["contentUrl"] == "https://ex/image.png"
    assert len(parsed.file_attachments) == 1
    assert parsed.file_attachments[0]["contentUrl"] == "https://ex/report.pdf"


def test_extract_content_returns_none_when_empty():
    # message with no text and no attachments — nothing to do
    activity = {"type": "message", "text": ""}
    assert extract_activity_content(activity) is None


def test_extract_content_image_only_still_returns():
    activity = {
        "type": "message",
        "text": "",
        "attachments": [{"contentType": "image/png", "contentUrl": "https://ex/img.png"}],
    }
    parsed = extract_activity_content(activity)
    assert parsed is not None
    assert parsed.text == ""
    assert len(parsed.image_attachments) == 1


# === send_teams_message_async ===


@pytest.mark.asyncio
async def test_send_message_posts_markdown_activity():
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async(
            "https://svc.example.com",
            "conv-1",
            "hello",
            cfg,
            reply_to_activity_id="act-1",
        )
    mock_post.assert_awaited_once()
    args, _kwargs = mock_post.call_args
    service_url, conversation_id, activity = args[0], args[1], args[2]
    assert service_url == "https://svc.example.com"
    assert conversation_id == "conv-1"
    assert activity["type"] == "message"
    assert activity["text"] == "hello"
    assert activity["textFormat"] == "markdown"
    assert activity["replyToId"] == "act-1"


@pytest.mark.asyncio
async def test_send_message_skips_empty_content():
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", "", cfg)
        await send_teams_message_async("svc", "conv", "   ", cfg)
        await send_teams_message_async("svc", "conv", None, cfg)
    mock_post.assert_not_called()


@pytest.mark.asyncio
async def test_send_message_preserves_numbered_lines_and_utf16_budget():
    lines = [str(i) for i in range(1, 1501)]
    long_lines = ["\U00010400" * 1000 + line for line in lines[:30]]
    for case in (lines, long_lines):
        with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
            await send_teams_message_async("svc", "conv", "\n".join(case), _make_config())
        payloads = [call.args[2] for call in post.await_args_list]
        assert all(payload["textFormat"] == "markdown" for payload in payloads)
        assert all(len(payload["text"].encode("utf-16-le")) <= 80_000 for payload in payloads)
        assert "".join(payload["text"] for payload in payloads) == "  \n".join(case)


@pytest.mark.asyncio
async def test_send_message_hard_breaks_leave_markdown_structure_intact():
    markdown = (
        "# Results #\nfirst\nsecond\n\nnext  \nline\\\nlast\n\n"
        "```text\ncode\nmore code\n```\n~~~\ncode\nmore code\n~~~\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\nA | B\n--- | ---\n1 | 2\n\n| A |\n|---|\n| 1 |\n\n"
        "Heading\n-------\n1. One\n2. Two"
    )
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async("svc", "conv", markdown, _make_config())
    post.assert_awaited_once()
    payload = post.call_args.args[2]
    assert payload["text"] == markdown.replace("# Results #", "**Results**  ").replace(
        "first\nsecond", "first  \nsecond"
    )


@pytest.mark.asyncio
async def test_send_message_italics_wraps_each_line():
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", "line1\nline2", cfg, italics=True)
    activity = mock_post.call_args.args[2]
    # Two trailing spaces, not a bare newline: this is sent as markdown, which
    # renders a single newline as a space and welds the lines into one
    # paragraph. Reasoning is the only caller, and it is a list of steps.
    assert activity["text"] == "_line1_  \n_line2_"


@pytest.mark.parametrize(
    "message,expected",
    [
        *[(f"{'#' * level} Choose the default database", "**Choose the default database**") for level in range(1, 7)],
        (
            "## Choose the default database\nUse SQLite\nKeep # in text",
            "**Choose the default database**  \n_Use SQLite_  \n_Keep # in text_",
        ),
        ("#hashtag\n####### Not a heading\n\nDone", "_#hashtag_  \n_####### Not a heading_\n\n_Done_"),
    ],
)
@pytest.mark.asyncio
async def test_send_message_italics_formats_headings(message, expected):
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", message, _make_config(), italics=True)
    mock_post.assert_awaited_once()
    assert mock_post.call_args.args[2]["text"] == expected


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
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async("svc", "conv", original, _make_config(), italics=reasoning)
    post.assert_awaited_once()
    assert post.call_args.args[2]["text"] == expected


@pytest.mark.asyncio
async def test_send_message_tags_only_prose_across_two_parts():
    protected = "[@Ann](https://example.com/@Ann) https://example.com/@Ann team@Ann.example `@Ann`"
    line = f"Hi @Ann and @Ann. {protected}"
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async(
            "svc", "conv", line + "\n\n" + "x" * 39985 + " @Ann", _make_config(), mention_ids={"Ann": "u"}
        )
        first, second = [call.args[2] for call in post.await_args_list]
        entity = {"type": "mention", "text": "<at>Ann</at>", "mentioned": {"id": "u", "name": "Ann"}}
        assert first["entities"] == second["entities"] == [entity]
        assert first["text"] == f"Hi <at>Ann</at> and <at>Ann</at>. {protected}\n\n"
        assert second["text"].endswith(" <at>Ann</at>")
        post.reset_mock()
        await send_teams_message_async("svc", "conv", "Hi @Ann", _make_config(), italics=True, mention_ids={"Ann": "u"})
    payload = post.call_args.args[2]
    assert payload["text"] == "_Hi @Ann_"
    assert "entities" not in payload


@pytest.mark.asyncio
async def test_hard_break_at_exact_utf16_budget():
    first = "\U00010400" * 19998
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async("svc", "conv", first + "\r\nend", _make_config())
    parts = [call.args[2]["text"] for call in post.await_args_list]
    assert parts == [first + "  \r\n", "end"]
    assert len(parts[0].encode("utf-16-le")) == 80_000


@pytest.mark.asyncio
async def test_send_message_coerces_pydantic_model():
    from pydantic import BaseModel

    class Payload(BaseModel):
        answer: str

    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", Payload(answer="42"), cfg)
    activity = mock_post.call_args.args[2]
    assert '"answer": "42"' in activity["text"]


# === send_teams_message_async — bot identity ===


@pytest.mark.asyncio
async def test_send_message_includes_bot_identity():
    """`from` is passed through when the caller supplies it."""
    cfg = _make_config()
    bot_id = {"id": "28:bot-guid", "name": "Agno Bot"}
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", "hi", cfg, bot_identity=bot_id)
    activity = mock_post.call_args.args[2]
    assert activity["from"] == bot_id


@pytest.mark.asyncio
async def test_send_message_omits_bot_identity_when_absent():
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await send_teams_message_async("svc", "conv", "hi", cfg)
    activity = mock_post.call_args.args[2]
    assert "from" not in activity


@pytest.mark.asyncio
async def test_typing_indicator_sends_typing_activity():
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await typing_indicator_async("svc", "conv-1", cfg, reply_to_activity_id="act-1")
    activity = mock_post.call_args.args[2]
    assert activity["type"] == "typing"
    assert activity["replyToId"] == "act-1"


@pytest.mark.asyncio
async def test_typing_indicator_includes_bot_identity():
    cfg = _make_config()
    bot_id = {"id": "28:bot-guid"}
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as mock_post:
        await typing_indicator_async("svc", "conv", cfg, bot_identity=bot_id)
    activity = mock_post.call_args.args[2]
    assert activity["from"] == bot_id
    assert activity["type"] == "typing"


@pytest.mark.asyncio
async def test_typing_indicator_swallows_errors():
    cfg = _make_config()
    with patch(
        "agno.os.interfaces.msteams.helpers._post_activity",
        new_callable=AsyncMock,
        side_effect=RuntimeError("boom"),
    ):
        # Must not raise — typing failures are non-fatal
        await typing_indicator_async("svc", "conv-1", cfg)


# === conversation reference helpers ===


def test_build_conversation_ref_shape():
    ref = build_conversation_ref("https://svc", "conv-1", {"id": "28:bot", "name": "Bot"})
    assert ref == {
        "service_url": "https://svc",
        "conversation_id": "conv-1",
        "bot_identity": {"id": "28:bot", "name": "Bot"},
        "recipient": None,
    }


def test_build_conversation_ref_allows_none_bot_identity():
    # Should never happen in practice, but the helper mustn't blow up
    ref = build_conversation_ref("https://svc", "conv-1", None)
    assert ref["bot_identity"] is None


def test_extract_conversation_ref_returns_none_when_missing():
    assert extract_conversation_ref(None) is None
    assert extract_conversation_ref({}) is None
    assert extract_conversation_ref({"unrelated": "value"}) is None


def test_extract_conversation_ref_rejects_incomplete_ref():
    bad = {"msteams_conversation_ref": {"conversation_id": "conv-1"}}
    assert extract_conversation_ref(bad) is None

    bad = {"msteams_conversation_ref": {"service_url": "https://svc"}}
    assert extract_conversation_ref(bad) is None

    bad = {"msteams_conversation_ref": "garbage"}
    assert extract_conversation_ref(bad) is None


def test_extract_conversation_ref_returns_valid_ref():
    session_data = {
        "session_state": {"foo": "bar"},
        "msteams_conversation_ref": {
            "service_url": "https://svc",
            "conversation_id": "conv-1",
            "bot_identity": {"id": "28:bot"},
        },
    }
    ref = extract_conversation_ref(session_data)
    assert ref is not None
    assert ref["service_url"] == "https://svc"
    assert ref["bot_identity"] == {"id": "28:bot"}


def test_merge_conversation_ref_preserves_existing_keys():
    existing = {"session_state": {"foo": "bar"}, "images": ["x.png"]}
    ref = build_conversation_ref("https://svc", "conv-1", {"id": "28:bot"})
    merged = merge_conversation_ref(existing, ref)

    assert "msteams_conversation_ref" not in existing
    assert merged["session_state"] == {"foo": "bar"}
    assert merged["images"] == ["x.png"]
    assert merged["msteams_conversation_ref"] == ref


def test_merge_conversation_ref_handles_none_session_data():
    ref = build_conversation_ref("https://svc", "conv-1", None)
    merged = merge_conversation_ref(None, ref)
    assert merged == {"msteams_conversation_ref": ref}


def test_merge_conversation_ref_overwrites_stale_ref():
    old_ref = build_conversation_ref("https://old-svc", "old-conv", None)
    existing = {"msteams_conversation_ref": old_ref}
    new_ref = build_conversation_ref("https://new-svc", "new-conv", {"id": "28:bot"})
    merged = merge_conversation_ref(existing, new_ref)
    assert merged["msteams_conversation_ref"]["service_url"] == "https://new-svc"


@pytest.mark.asyncio
async def test_download_attachments_returns_images_and_files():
    parsed = ActivityContent(
        text="hi",
        image_attachments=[{"contentUrl": "https://ex/i.png"}],
        file_attachments=[{"contentUrl": "https://ex/f.pdf"}],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        if url.endswith(".png"):
            return b"pngbytes", "image/png"
        return b"%PDF-1.4", "application/pdf"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert skipped == []
    assert "images" in run_kwargs
    assert len(run_kwargs["images"]) == 1
    assert run_kwargs["images"][0].content == b"pngbytes"
    assert "files" in run_kwargs
    assert len(run_kwargs["files"]) == 1
    assert run_kwargs["files"][0].content == b"%PDF-1.4"


@pytest.mark.asyncio
async def test_download_attachments_image_keeps_the_activitys_declared_type():
    """Teams serves its attachment CDN as application/octet-stream, which the
    model rejects outright. The activity already declares the real type -- it is
    what classified this attachment as an image -- so it wins over the header."""
    parsed = ActivityContent(
        text="hi",
        image_attachments=[{"contentType": "image/png", "contentUrl": "https://ex/i.png"}],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        return b"pngbytes", "application/octet-stream"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert skipped == []
    assert run_kwargs["images"][0].mime_type == "image/png"


@pytest.mark.asyncio
async def test_download_attachments_records_failures():
    parsed = ActivityContent(
        text="hi",
        image_attachments=[{"contentUrl": "https://ex/i.png"}],
        file_attachments=[{"contentUrl": "https://ex/f.pdf"}],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        return None, None

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert run_kwargs == {}
    assert "image" in skipped
    assert "file" in skipped


@pytest.mark.asyncio
async def test_download_attachments_skips_missing_url():
    """No url means nothing to fetch, so no request is made -- but the attachment is
    still gone, and the user hears about it the same way a failed download is
    reported."""
    parsed = ActivityContent(
        text="hi",
        image_attachments=[{"contentType": "image/png"}],
        file_attachments=[],
    )
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._download_attachment", new_callable=AsyncMock) as mock_dl:
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)
    mock_dl.assert_not_called()
    assert run_kwargs == {}
    assert skipped == ["image"]


@pytest.mark.asyncio
async def test_download_attachments_unsupported_mime_is_skipped():
    """An unsupported type cannot be forwarded at all. mime_type=None does not hide
    it: the model re-derives the type from the filename and the provider rejects the
    whole run, so the user loses their text along with the attachment. Skipping the
    file and telling them keeps the message alive."""
    parsed = ActivityContent(
        text="see attached",
        image_attachments=[],
        file_attachments=[
            {"contentUrl": "https://ex/report", "name": "report.bin"},
            {"contentUrl": "https://ex/clip", "name": "clip.mp4"},
        ],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        # no content-type header at all, then a type outside the allowlist
        return (b"binbytes", None) if url.endswith("report") else (b"mp4bytes", "video/mp4")

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert "files" not in run_kwargs
    assert skipped == ["report.bin", "clip.mp4"]


def test_extract_content_classifies_a_file_that_carries_only_a_download_url():
    """_attachment_download_url prefers content.downloadUrl, so gating classification
    on contentUrl makes that preference unreachable for an attachment that has only
    the one field. The attachment is then dropped before anything can report it."""
    activity = {
        "type": "message",
        "text": "see attached",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.teams.file.download.info",
                "name": "report.pdf",
                "content": {"downloadUrl": "https://ex/dl/report.pdf"},
            }
        ],
    }

    parsed = extract_activity_content(activity)

    assert parsed is not None
    assert len(parsed.file_attachments) == 1


@pytest.mark.asyncio
async def test_download_attachments_reports_an_attachment_with_no_url():
    """A failed download is reported; a missing url was not, so the attachment
    vanished with the user told nothing at all. Both are the same loss to them."""
    parsed = ActivityContent(
        text="see attached",
        image_attachments=[{"contentType": "image/png"}],
        file_attachments=[{"name": "report.pdf"}],
    )
    cfg = _make_config()

    run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert run_kwargs == {}
    assert skipped == ["image", "report.pdf"]


@pytest.mark.asyncio
async def test_download_attachments_image_sent_as_a_file_is_still_an_image():
    """Teams classifies a pasted image as image/* but an uploaded one as a file
    attachment, so the paperclip path arrives here rather than in image_attachments.
    File's allowlist carries no image types, so testing it against that list drops
    the photo and tells the user it could not be read. It is an image either way."""
    parsed = ActivityContent(
        text="what is in this",
        image_attachments=[],
        file_attachments=[
            {
                "contentType": "application/vnd.microsoft.teams.file.download.info",
                "contentUrl": "https://ex/photo",
                "name": "photo.png",
            }
        ],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        return b"pngbytes", "image/png"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert skipped == []
    assert "files" not in run_kwargs
    assert len(run_kwargs["images"]) == 1
    assert run_kwargs["images"][0].content == b"pngbytes"
    assert run_kwargs["images"][0].mime_type == "image/png"


@pytest.mark.asyncio
async def test_download_attachments_resolves_supported_mime_from_filename():
    """A download that omits content-type must not cost the user a supported file:
    the type is resolved from the name, the way the model would have."""
    parsed = ActivityContent(
        text="see attached",
        image_attachments=[],
        file_attachments=[{"contentUrl": "https://ex/report", "name": "report.pdf"}],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        return b"%PDF-1.4", None

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert skipped == []
    assert run_kwargs["files"][0].mime_type == "application/pdf"


@pytest.mark.asyncio
async def test_download_attachments_prefers_content_download_url():
    """The pre-authorised link is content.downloadUrl; contentUrl is SharePoint."""
    parsed = ActivityContent(
        text="see attached",
        image_attachments=[],
        file_attachments=[
            {
                "contentType": "application/vnd.microsoft.teams.file.download.info",
                "name": "report.pdf",
                "contentUrl": "https://sharepoint.example/personal/report.pdf",
                "content": {"downloadUrl": "https://download.example/preauth/report.pdf", "uniqueId": "u1"},
            }
        ],
    )
    cfg = _make_config()
    requested = []

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        requested.append(url)
        return b"%PDF-1.4", "application/pdf"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert requested == ["https://download.example/preauth/report.pdf"]
    assert skipped == []
    assert run_kwargs["files"][0].content == b"%PDF-1.4"


@pytest.mark.asyncio
async def test_download_attachments_falls_back_to_content_url():
    """Inline attachments without a content.downloadUrl still use contentUrl."""
    parsed = ActivityContent(
        text="hi",
        image_attachments=[],
        file_attachments=[{"contentUrl": "https://ex/plain.pdf", "name": "plain.pdf"}],
    )
    cfg = _make_config()
    requested = []

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        requested.append(url)
        return b"bytes", "application/pdf"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        await download_attachments_async(parsed, cfg)

    assert requested == ["https://ex/plain.pdf"]


@pytest.mark.asyncio
async def test_download_attachments_supported_mime_is_preserved():
    """A type on the allowlist must survive unchanged — the guard must not blanket-None."""
    parsed = ActivityContent(
        text="hi",
        image_attachments=[],
        file_attachments=[{"contentUrl": "https://ex/f.pdf", "name": "f.pdf"}],
    )
    cfg = _make_config()

    async def fake_download(url, config, use_bot_token=False, **kwargs):
        return b"%PDF-1.4", "application/pdf"

    with patch("agno.os.interfaces.msteams.helpers._download_attachment", side_effect=fake_download):
        run_kwargs, skipped = await download_attachments_async(parsed, cfg)

    assert skipped == []
    assert run_kwargs["files"][0].mime_type == "application/pdf"
    assert run_kwargs["files"][0].filename == "f.pdf"


# === _clean_mention_text ===


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url,download_url,authorized",
    [
        ("https://svc/file", None, True),
        ("https://other/file", None, False),
        ("https://svc/file", "https://svc/preauthorized", False),
        ("https://svc/file", " ", True),
    ],
)
async def test_attachment_token_only_for_verified_host(url, download_url, authorized):
    import httpx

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
        kwargs, skipped = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[att]), cfg, service_url="https://svc/"
        )
    assert not skipped
    assert kwargs["files"][0].content == b"%PDF-1.4"
    assert (seen[0].headers.get("Authorization") == "Bearer bot-token") == authorized
    assert token.await_count == int(authorized)
    assert str(seen[0].url) == ((download_url or "").strip() or url)


@pytest.mark.asyncio
@pytest.mark.parametrize("with_length", [False, True])
async def test_attachment_size_cap(with_length):
    import httpx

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
        kwargs, skipped = await download_attachments_async(parsed, _make_config(), max_file_size=5)
    assert kwargs == {}
    assert skipped == ["report.pdf (too large)"]
    assert parsed.text == "still here"
    assert len(chunks_read) == (0 if with_length else 2)
    assert client.is_closed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mime,name,field",
    [
        ("application/octet-stream", "photo.png", "images"),
        ("application/octet-stream", "report.pdf", "files"),
        ("application/zip", "archive.zip", None),
        ("application/x-zip-compressed", "archive.zip", None),
        ("application/x-zip", "archive.zip", None),
    ],
)
async def test_attachment_type_resolution(mime, name, field):
    parsed = ActivityContent(text="keep text", file_attachments=[{"name": name, "contentUrl": "https://ex/file"}])
    with patch(
        "agno.os.interfaces.msteams.helpers._download_attachment",
        new_callable=AsyncMock,
        return_value=(b"%PDF-1.4" if name.endswith(".pdf") else b"content", mime),
    ):
        kwargs, skipped = await download_attachments_async(parsed, _make_config())
    assert parsed.text == "keep text"
    if field:
        assert skipped == []
        assert len(kwargs[field]) == 1
        assert kwargs[field][0].mime_type != "application/octet-stream"
    else:
        assert kwargs == {}
        assert skipped == [name]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, None, "invalid-url"])
async def test_failed_download_logs_no_url_or_exception_text(status, caplog):
    import httpx

    url = "https://example.com/report.pdf?tempauth=SECRET123"

    def handle(request):
        if status == "invalid-url":
            raise httpx.InvalidURL(f"Invalid URL: {url}")
        if status:
            return httpx.Response(status)
        raise httpx.ReadError(f"Failed at {url}", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with patch("httpx.AsyncClient", return_value=client):
        kwargs, skipped = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[{"name": "report.pdf", "contentUrl": url}]), _make_config()
        )
    assert kwargs == {}
    assert skipped == ["report.pdf"]
    assert "report.pdf" not in caplog.text
    error_class = "InvalidURL" if status == "invalid-url" else "HTTPStatusError" if status else "ReadError"
    assert error_class in caplog.text
    if status == 403:
        assert "403" in caplog.text
    assert url not in caplog.text
    assert "SECRET123" not in caplog.text


@pytest.mark.asyncio
async def test_streamed_attachment_error_logs_only_safe_fields(caplog):
    import httpx

    class ErrorBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":{"code":"private-principal-id","message":"user@example.com ?tempauth=SECRET"}}'

    url = "https://private-tenant.example/user@example.com?tempauth=SECRET"
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(403, headers={"Content-Type": "application/json"}, stream=ErrorBody())
        )
    )
    with patch("httpx.AsyncClient", return_value=client):
        kwargs, skipped = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[{"name": "report.pdf", "contentUrl": url}]), _make_config()
        )
    assert (kwargs, skipped) == ({}, ["report.pdf"])
    assert "GET status=403" in caplog.text
    assert all(
        value not in caplog.text
        for value in (url, "private-tenant.example", "private-principal-id", "user@example.com", "SECRET")
    )


@pytest.mark.asyncio
async def test_download_failure_does_not_log_caller_controlled_name(caplog):
    import httpx

    secret_url = "https://example.com/doc?sig=SECRET123"
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(403)))
    with patch("httpx.AsyncClient", return_value=client):
        kwargs, skipped = await download_attachments_async(
            ActivityContent(text="hi", file_attachments=[{"name": secret_url, "contentUrl": secret_url}]),
            _make_config(),
        )
    assert kwargs == {}
    assert skipped == [secret_url]
    assert secret_url not in caplog.text
    assert "SECRET123" not in caplog.text


def test_clean_mention_returns_empty_for_empty_input():
    assert _clean_mention_text("") == ""


def test_clean_mention_returns_empty_for_none_input():
    # activity.get("text") can be None if the field is absent
    assert _clean_mention_text(None) == ""  # type: ignore[arg-type]


def test_clean_mention_preserves_other_mentions():
    text = "<at>Bot</at> hi <at>User</at> there"
    assert _clean_mention_text(text) == "@Bot hi @User there"


@pytest.mark.parametrize("mentioned_id,expected", [("bot", ""), ("other", "@Bot")])
def test_mention_only_is_a_message(mentioned_id, expected):
    activity = {
        "type": "message",
        "text": " <at>Bot</at> ",
        "recipient": {"id": "bot", "name": "Display"},
        "entities": [{"type": "mention", "text": "<at>Bot</at>", "mentioned": {"id": mentioned_id}}],
    }
    assert extract_activity_content(activity).text == expected


def test_clean_mention_case_insensitive():
    text = "<AT>Bot</AT> hello"
    assert _clean_mention_text(text) == "@Bot hello"


def test_clean_mention_leaves_plain_text_alone():
    assert _clean_mention_text("just some text") == "just some text"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content,mime,expected",
    [
        (b"\x89PNG\r\n\x1a\n0000", "application/octet-stream", "image/png"),
        (b"\xff\xd8\xff000000000", "image/png", "image/jpeg"),
        (b"GIF89a000000", "image/*", "image/gif"),
        (b"RIFF0000WEBP", None, "image/webp"),
        (b"unknown", "image/png", "image/png"),
        (b"unknown", "image/*", None),
        (b"unknown", "application/octet-stream", None),
    ],
)
async def test_wildcard_pasted_image_gets_concrete_mime_or_is_skipped(content, mime, expected):
    parsed = ActivityContent(
        text="see image", image_attachments=[{"contentType": "image/*", "contentUrl": "https://svc/image"}]
    )
    with patch("agno.os.interfaces.msteams.helpers._download_attachment", return_value=(content, mime)):
        kwargs, skipped = await download_attachments_async(parsed, _make_config())
    if expected is None:
        assert kwargs == {}
        assert skipped == ["image"]
    else:
        assert kwargs["images"][0].mime_type == expected
        assert skipped == []


# === Connector retry ===


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header,delay",
    [("7", 7), ("future", 9), ("past", 0), ("invalid", 1.25), ("-1", 1.25), ("0", 0)],
)
async def test_connector_retry_after(header, delay):
    from email.utils import formatdate

    import httpx

    now = 1_770_000_000
    if header in ("future", "past"):
        header = formatdate(now + (9 if header == "future" else -9), usegmt=True)
    attempts = []

    def handle(request):
        attempts.append(request)
        return httpx.Response(429, headers={"Retry-After": header}) if len(attempts) == 1 else httpx.Response(200)

    cfg = _make_config(app_id="", app_password="")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with (
        patch("httpx.AsyncClient", return_value=client),
        patch("agno.os.interfaces.msteams.helpers.time.time", return_value=now),
        patch("random.uniform", return_value=0.25),
        patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        await _post_activity("https://svc", "c", {"type": "message"}, cfg)
    sleep.assert_awaited_once_with(delay)
    assert len(attempts) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [429, 412, 500, 502, 504, "timeout"])
async def test_connector_retry_limit_and_non_replay(failure):
    import httpx

    attempts = []

    def handle(request):
        attempts.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("no response", request=request)
        return httpx.Response(failure)

    cfg = _make_config(app_id="", app_password="")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with (
        patch("httpx.AsyncClient", return_value=client),
        patch("random.uniform", return_value=0.5),
        patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
        pytest.raises(httpx.ReadTimeout if failure == "timeout" else httpx.HTTPStatusError),
    ):
        await _post_activity("https://svc", "c", {"type": "message"}, cfg)
    assert len(attempts) == (4 if failure in (429, 412) else 1)
    assert [call.args[0] for call in sleep.await_args_list] == ([1.5, 2.5, 4.5] if failure in (429, 412) else [])


@pytest.mark.asyncio
async def test_multipart_reply_retries_only_the_throttled_part():
    import json

    import httpx

    texts = []
    first = "a" * 40_000

    def handle(request):
        texts.append(json.loads(request.content)["text"])
        return httpx.Response(429 if len(texts) == 2 else 200)

    cfg = _make_config(app_id="", app_password="")
    async_client = httpx.AsyncClient
    transport = httpx.MockTransport(handle)
    with (
        patch("httpx.AsyncClient", side_effect=lambda **kwargs: async_client(transport=transport, **kwargs)),
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        await send_teams_message_async("https://svc", "c", first + "b", cfg)
    assert texts == [first, "b", "b"]


# === Member lookup ===


@pytest.mark.parametrize(
    "fields,from_id,activity_oid,expected",
    [
        ({"aadObjectId": "oid", "objectId": "oid"}, "u", "oid", "oid"),
        ({"objectId": "oid"}, "u", None, "oid"),
        ({}, "u", "oid", "oid"),
        ({"aadObjectId": "oid"}, "wrong", "oid", None),
        ({"aadObjectId": "oid", "objectId": "other"}, "u", None, None),
        ({"aadObjectId": "oid"}, "u", "other", None),
        ({"tenantId": None, "aadObjectId": "oid"}, "u", "oid", None),
        ({}, "u", None, None),
        ({"objectId": 42}, "u", "oid", None),
        ({"objectId": "oid"}, "u", [], None),
    ],
)
def test_validate_member_binds_roster_to_activity(fields, from_id, activity_oid, expected):
    from agno.os.interfaces.msteams.helpers import validate_member

    member = {"id": "u", "tenantId": "tid", **fields}
    assert validate_member(member, from_id, activity_oid) == (None if expected is None else ("tid", expected, member))


def test_member_cache_keeps_only_validated_roster_data_for_600_seconds():
    from agno.os.interfaces.msteams.helpers import _MemberCache, validate_member

    cache = _MemberCache()
    key = ("https://svc", "conv", "u")
    member = {"id": "u", "tenantId": "tid"}
    with patch("agno.os.interfaces.msteams.helpers.time.monotonic", return_value=100) as clock:
        cache.set(key, validate_member({**member, "id": "wrong"}, "u", "oid"))
        assert cache.get(key) is None
        cache.set(key, validate_member(member, "u", "oid"))
        clock.return_value = 699.99
        cached = cache.get(key)
        assert cached == member
        assert validate_member(cached, "u", None) is None
        assert cache.get(("https://svc", "different-conv", "u")) is None
        clock.return_value = 700
        assert cache.get(key) is None


def test_member_cache_evicts_oldest_even_when_read():
    from agno.os.interfaces.msteams.helpers import _MemberCache, validate_member

    cache = _MemberCache()
    for index in range(4096):
        uid = str(index)
        cache.set(("https://svc", "conv", uid), validate_member({"id": uid, "tenantId": "tid"}, uid, "oid"))
    assert cache.get(("https://svc", "conv", "0")) is not None
    cache.set(("https://svc", "conv", "new"), validate_member({"id": "new", "tenantId": "tid"}, "new", "oid"))
    assert cache.get(("https://svc", "conv", "0")) is None
    assert cache.get(("https://svc", "conv", "1")) is not None
    assert cache.get(("https://svc", "conv", "new")) is not None


@pytest.mark.asyncio
async def test_get_member_async_retries_encoded_authenticated_get():
    import httpx

    from agno.os.interfaces.msteams.helpers import get_member_async

    member = {"id": "29:a/b?#", "tenantId": "tid"}
    requests = []

    def handle(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json=member)

    cfg = _make_config(request_timeout=11)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle), timeout=cfg.request_timeout)
    with (
        patch("httpx.AsyncClient", return_value=client) as factory,
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", return_value="synthetic-token") as token,
        patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        assert await get_member_async("https://svc/base/", "19:thread;messageid=1", member["id"], cfg) == member
    factory.assert_called_once_with(timeout=11)
    token.assert_awaited_once_with(cfg)
    sleep.assert_awaited_once_with(2)
    assert [request.method for request in requests] == ["GET", "GET"]
    assert all(
        request.url.raw_path == b"/base/v3/conversations/19%3Athread%3Bmessageid%3D1/members/29%3Aa%2Fb%3F%23"
        for request in requests
    )
    assert all(request.headers["Authorization"] == "Bearer synthetic-token" for request in requests)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["status", "timeout", "bad-json", "not-object", "wrong-id", "missing-tenant", "token"]
)
async def test_get_member_async_fails_without_logging_private_values(failure, caplog):
    import httpx

    from agno.os.interfaces.msteams.helpers import get_member_async

    sentinel = "PRIVATE-SENTINEL"

    def handle(request):
        if failure == "timeout":
            raise httpx.ReadTimeout(sentinel, request=request)
        if failure == "status":
            return httpx.Response(403, text=sentinel)
        if failure == "bad-json":
            return httpx.Response(200, text=sentinel)
        payloads = {
            "not-object": [sentinel],
            "wrong-id": {"id": sentinel, "tenantId": "tid"},
            "missing-tenant": {"id": "u"},
        }
        return httpx.Response(200, json=payloads[failure])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with (
        patch("httpx.AsyncClient", return_value=client),
        patch(
            "agno.os.interfaces.msteams.helpers._get_bot_token",
            return_value=sentinel,
            side_effect=RuntimeError(sentinel) if failure == "token" else None,
        ),
    ):
        assert await get_member_async("https://svc/PRIVATE-SENTINEL", "conv", "u", _make_config()) is None
    if failure == "status":
        assert "403" in caplog.text
    if failure == "timeout":
        assert "ReadTimeout" in caplog.text
    assert sentinel not in caplog.text


# === Image replies ===


def _png(width=2):
    from struct import pack
    from zlib import compress, crc32

    def chunk(kind, data):
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", pack(">IIBBBBB", width, 1, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", compress(b"\0" * (width + 1)))
        + chunk(b"IEND", b"")
    )


def _image_bytes(kind):
    from base64 import b64decode

    jpeg = (
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
        "2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAxEB/"
        "8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAABgf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCLAGVxf//Z"
    )
    gif = b64decode("R0lGODdhAgACAIEAAP8AAAAAAAAAAAAAACwAAAAAAgACAAAIBgABCAQQEAA7")
    return {
        "png": _png(),
        "jpeg": b64decode(jpeg),
        "gif": gif,
        "oversize": _png(1500),
        "animated": gif[:-1] + gif[25:],
        "webp": b64decode(
            "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoCAAIAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA="
        ),
        "truncated-png": _png()[:-5],
        "truncated-jpeg": b64decode(jpeg)[:-2],
        "truncated-gif": gif[:-1],
    }[kind]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", ["png", "jpeg", "gif", "oversize", "animated", "webp", "truncated-png", "truncated-jpeg", "truncated-gif"]
)
async def test_images_to_attachments_accepts_only_supported_complete_images(kind):
    from base64 import b64decode

    from agno.media import Image
    from agno.os.interfaces.msteams.helpers import images_to_attachments

    data = _image_bytes(kind)
    attachments, skipped = await images_to_attachments(
        [Image(content=data, mime_type="image/webp")], set(), allow_filepath=True
    )
    if kind in ("png", "jpeg", "gif"):
        assert skipped == 0
        (attachment,) = attachments
        assert attachment["name"]
        assert attachment["contentType"] == f"image/{kind}"
        prefix, encoded = attachment["contentUrl"].split(",", 1)
        assert prefix == f"data:image/{kind};base64"
        assert b64decode(encoded) == data
    else:
        assert attachments == [] and skipped == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("oversize", [False, True])
async def test_images_to_attachments_reads_local_file_off_loop_and_caps_read(tmp_path, oversize):
    from pathlib import Path
    from threading import get_ident

    from agno.media import Image
    from agno.os.interfaces.msteams.helpers import images_to_attachments

    loop_thread = get_ident()
    path = tmp_path / "test.png"
    path.write_bytes(b"x" * (1024 * 1024 + 128) if oversize else _png())
    path_open = Path.open
    reads = []

    def tracked_open(file, *args, **kwargs):
        stream = path_open(file, *args, **kwargs)
        read = stream.read

        def tracked_read(size=-1):
            reads.append((get_ident(), size))
            return read(size)

        stream.read = tracked_read
        return stream

    with patch.object(Path, "open", tracked_open):
        attachments, skipped = await images_to_attachments([Image(filepath=path)], set(), allow_filepath=True)
    [(read_thread, size)] = reads
    assert read_thread != loop_thread and size == 1024 * 1024 + 1
    assert len(attachments) == int(not oversize) and skipped == int(oversize)


@pytest.mark.asyncio
async def test_image_reply_moves_links_after_text_without_counting_inline_bytes():
    from agno.os.interfaces.msteams.helpers import plan_activities

    text = "🙂" * 20_000
    inline = {"name": "inline", "contentType": "image/png", "contentUrl": "data:image/png;base64," + "a" * 90_000}
    link = {"name": "link", "contentType": "image/png", "contentUrl": "https://example.test/image.png"}
    assert plan_activities([text], [inline, link]) == [(text, [inline]), ("", [link])]


@pytest.mark.asyncio
async def test_image_reply_sends_attachment_only_batches_and_drops_oversized_link():
    attachments = [
        {"name": str(i), "contentType": "image/png", "contentUrl": f"https://example.test/{i}.png"} for i in range(11)
    ]
    cfg = _make_config()
    with patch("agno.os.interfaces.msteams.helpers._post_activity", new_callable=AsyncMock) as post:
        await send_teams_message_async("svc", "conv", None, cfg, attachments=attachments)
        first, second = [call.args[2] for call in post.await_args_list]
        assert not first.get("text") and not second.get("text")
        assert first["attachments"] == attachments[:10] and second["attachments"] == attachments[10:]
        post.reset_mock()
        oversized = {**attachments[0], "contentUrl": "https://example.test/" + "🙂" * 20_000}
        await send_teams_message_async("svc", "conv", "Keep me", cfg, attachments=[oversized])
        post.assert_awaited_once()
        payload = post.await_args.args[2]
        assert payload["text"] == "Keep me\n\n[Some images could not be shown]"
        assert not payload.get("attachments")


# === _post_activity error path ===


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["json", "text", "transport"])
async def test_connector_errors_log_safe_diagnostics(failure, caplog):
    import httpx

    secret_url = "https://example.com/doc?tempauth=SECRET123"
    user_id = "user@example.com"
    cfg = _make_config()

    async def post(self, url, **kwargs):
        request = httpx.Request("POST", url)
        if failure == "transport":
            raise httpx.ReadError(secret_url, request=request)
        if failure == "json":
            return httpx.Response(
                403, request=request, json={"error": {"code": "PRIVATE-CODE-SENTINEL", "message": secret_url}}
            )
        return httpx.Response(403, request=request, text=secret_url)

    with (
        patch("httpx.AsyncClient.post", new=post),
        patch("agno.os.interfaces.msteams.helpers._get_bot_token", new_callable=AsyncMock, return_value="TOKEN123"),
    ):
        with pytest.raises(httpx.HTTPError):
            await _post_activity(f"https://svc/{user_id}", "c", {"type": "message", "text": secret_url}, cfg)
    assert "POST" in caplog.text and "host=svc" not in caplog.text
    assert user_id not in caplog.text
    assert "tempauth" not in caplog.text
    assert all(not record.exc_info for record in caplog.records)
    assert secret_url not in caplog.text
    assert "SECRET123" not in caplog.text
    assert "TOKEN123" not in caplog.text
    assert "PRIVATE-CODE-SENTINEL" not in caplog.text
    if failure == "transport":
        assert "ReadError" in caplog.text
    else:
        assert "status=403" in caplog.text


@pytest.mark.asyncio
async def test_typing_failure_does_not_log_exception_text(caplog):
    with patch(
        "agno.os.interfaces.msteams.helpers._post_activity",
        new_callable=AsyncMock,
        side_effect=RuntimeError("https://example.com/doc?sig=SECRET123"),
    ):
        await typing_indicator_async("https://svc", "c", _make_config())
    assert "RuntimeError" in caplog.text
    assert "SECRET123" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statuses,retry_after,delays",
    [
        ([429, 200], "2", [2]),
        ([412, 200], "Thu, 01 Jan 1970 00:16:44 GMT", [4]),
        ([429], "31", []),
        ([429, 429, 429, 429], "invalid", [1, 2, 4]),
        ([502], "2", []),
        ([None], None, []),
    ],
)
async def test_connector_retry_is_bounded_and_only_for_explicit_rejections(statuses, retry_after, delays):
    import httpx

    called = []
    responses = iter(statuses)

    def handle(request):
        status = next(responses)
        called.append(status)
        if status is None:
            raise httpx.ReadTimeout("timeout", request=request)
        headers = {"Retry-After": retry_after} if retry_after is not None else {}
        return httpx.Response(status, headers=headers)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with (
        patch("httpx.AsyncClient", return_value=client),
        patch("agno.os.interfaces.msteams.helpers.time.time", return_value=1000),
        patch("random.uniform", return_value=0),
        patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        cfg = MSTeamsConfig(app_id="", app_password="", tenant_id="")
        if statuses[-1] == 200:
            await _post_activity("https://svc", "chat", {"type": "message"}, cfg)
        else:
            with pytest.raises(httpx.HTTPError):
                await _post_activity("https://svc", "chat", {"type": "message"}, cfg)
    assert called == statuses
    assert [call.args[0] for call in sleep.await_args_list] == delays


@pytest.mark.asyncio
async def test_post_activity_raises_on_http_status_error():
    """HTTP 4xx/5xx from Bot Connector must surface — router uses this
    to trigger the fallback error reply."""
    import httpx

    cfg = _make_config()
    cfg._cached_token = "tok"
    cfg._token_expires_at = time.time() + 3600

    request = httpx.Request("POST", "https://svc/v3/conversations/c/activities")
    response = httpx.Response(status_code=401, request=request, text="Unauthorized")

    async def fake_post(self, url, headers=None, json=None):
        return response

    with patch("httpx.AsyncClient.post", new=fake_post):
        with pytest.raises(httpx.HTTPStatusError):
            await _post_activity("https://svc", "conv-1", {"type": "message"}, cfg)


@pytest.mark.asyncio
async def test_post_activity_returns_none_when_response_has_no_json():
    """Bot Connector sometimes returns 200 with an empty body — the helper
    should treat that as success (no dict payload)."""
    cfg = _make_config()
    cfg._cached_token = "tok"
    cfg._token_expires_at = time.time() + 3600

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            raise ValueError("no json body")

    async def fake_post(self, url, headers=None, json=None):
        return FakeResp()

    with patch("httpx.AsyncClient.post", new=fake_post):
        result = await _post_activity("https://svc", "conv-1", {"type": "message"}, cfg)
    assert result is None


# === MSTeamsConfig tenant env override ===


def test_config_init_uses_arg_tenant_over_env():
    from unittest.mock import patch as _patch

    with _patch.dict(
        "os.environ",
        {
            "MICROSOFT_APP_ID": "app",
            "MICROSOFT_APP_PASSWORD": "pw",
            "MICROSOFT_APP_TENANT_ID": "env-tenant",
        },
        clear=True,
    ):
        cfg = MSTeamsConfig.init(tenant_id="arg-tenant")
    assert cfg.tenant_id == "arg-tenant"
