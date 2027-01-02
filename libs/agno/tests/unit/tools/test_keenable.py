import json
import socket
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from agno.tools.keenable import MAX_TRACKED_SESSIONS, KeenableTools

SEARCH_BODY = {
    "results": [
        {
            "title": "First result",
            "url": "https://example.com/first",
            # The API populates `snippet` with the page text and often leaves
            # `description` empty, so results are mapped from `snippet` first.
            "description": "",
            "snippet": "About the first result.",
        },
        {
            "title": "Second result",
            "url": "https://example.com/second",
            "description": "About the second result.",
            "snippet": "",
        },
    ]
}

FETCH_BODY = {
    "url": "https://example.com/article",
    "title": "An article",
    "content": "The article body as markdown.",
}


PUBLIC_IP = "93.184.215.14"


def _addrinfo(*ips):
    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips]


@pytest.fixture(autouse=True)
def clear_env(monkeypatch):
    monkeypatch.delenv("KEENABLE_API_KEY", raising=False)
    monkeypatch.delenv("KEENABLE_API_URL", raising=False)


@pytest.fixture(autouse=True)
def resolve_public(monkeypatch):
    """Resolve every hostname to a public address, so no test does a real DNS lookup."""
    monkeypatch.setattr("agno.tools.keenable.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo(PUBLIC_IP))


def _response(status_code=200, body=None):
    return httpx.Response(status_code=status_code, json=body if body is not None else SEARCH_BODY)


def test_keyless_by_default():
    """With no API key the public endpoint is used and no key header is sent."""
    tools = KeenableTools()
    assert tools.api_key is None

    with patch("agno.tools.keenable.httpx.post", return_value=_response()) as mock_post:
        tools.web_search("small language models")

    called_url = mock_post.call_args.args[0]
    headers = mock_post.call_args.kwargs["headers"]
    assert called_url == "https://api.keenable.ai/v1/search/public"
    assert "X-API-Key" not in headers
    assert headers["X-Keenable-Title"] == "Agno"


def test_api_key_switches_to_keyed_endpoint():
    tools = KeenableTools(api_key="test_key")

    with patch("agno.tools.keenable.httpx.post", return_value=_response()) as mock_post:
        tools.web_search("query")

    assert mock_post.call_args.args[0] == "https://api.keenable.ai/v1/search"
    assert mock_post.call_args.kwargs["headers"]["X-API-Key"] == "test_key"


def test_api_key_from_env_var(monkeypatch):
    monkeypatch.setenv("KEENABLE_API_KEY", "env_key")
    assert KeenableTools().api_key == "env_key"


def test_base_url_from_env_var(monkeypatch):
    monkeypatch.setenv("KEENABLE_API_URL", "https://api-test.keenable.ai/")
    assert KeenableTools().base_url == "https://api-test.keenable.ai"


def test_toolkit_registers_functions_by_flag():
    assert [f.name for f in KeenableTools().functions.values()] == ["web_search"]
    assert [f.name for f in KeenableTools(enable_search=False, enable_fetch=True).functions.values()] == [
        "fetch_url_content"
    ]
    assert sorted(f.name for f in KeenableTools(all=True).functions.values()) == [
        "fetch_url_content",
        "web_search",
    ]
    assert KeenableTools().name == "keenable_tools"


def test_toolkit_registers_async_variants_by_flag():
    """Each sync function has an async variant under the same name, for agent.arun()."""
    assert [f.name for f in KeenableTools().async_functions.values()] == ["web_search"]
    assert [f.name for f in KeenableTools(enable_search=False, enable_fetch=True).async_functions.values()] == [
        "fetch_url_content"
    ]
    assert sorted(f.name for f in KeenableTools(all=True).async_functions.values()) == [
        "fetch_url_content",
        "web_search",
    ]


def test_search_returns_markdown():
    with patch("agno.tools.keenable.httpx.post", return_value=_response()):
        output = KeenableTools().web_search("query")

    assert output.startswith("# query")
    assert "[First result](https://example.com/first)" in output
    assert "About the first result." in output
    assert "About the second result." in output


def test_search_returns_json():
    with patch("agno.tools.keenable.httpx.post", return_value=_response()):
        output = KeenableTools(format="json").web_search("query")

    payload = json.loads(output)
    assert payload["query"] == "query"
    assert [r["url"] for r in payload["results"]] == [
        "https://example.com/first",
        "https://example.com/second",
    ]


def test_search_respects_max_results():
    with patch("agno.tools.keenable.httpx.post", return_value=_response()):
        output = KeenableTools(format="json", max_results=1).web_search("query")

    assert len(json.loads(output)["results"]) == 1


def test_search_rejects_negative_max_results():
    assert "cannot be negative" in KeenableTools().web_search("query", max_results=-1)


def test_search_rejects_empty_query():
    assert "non-empty search query" in KeenableTools().web_search("   ")


def test_search_sends_pro_mode():
    with patch("agno.tools.keenable.httpx.post", return_value=_response()) as mock_post:
        KeenableTools().web_search("query")

    assert mock_post.call_args.kwargs["json"] == {"query": "query", "mode": "pro"}


def test_search_skips_results_without_url():
    body = {"results": [{"title": "No URL", "snippet": "dropped"}, SEARCH_BODY["results"][0]]}
    with patch("agno.tools.keenable.httpx.post", return_value=_response(body=body)):
        output = KeenableTools(format="json").web_search("query")

    assert [r["url"] for r in json.loads(output)["results"]] == ["https://example.com/first"]


def test_search_prefers_snippet_over_empty_description():
    """`description` is frequently empty while `snippet` holds the page text."""
    with patch("agno.tools.keenable.httpx.post", return_value=_response()):
        payload = json.loads(KeenableTools(format="json").web_search("query"))

    assert [r["content"] for r in payload["results"]] == [
        "About the first result.",
        "About the second result.",
    ]


def test_search_collapses_and_truncates_snippets():
    """Raw page text arrives with newlines, which would break the markdown layout."""
    body = {"results": [{"title": "T", "url": "https://example.com/x", "snippet": "one\ntwo   three\n\nfour"}]}
    with patch("agno.tools.keenable.httpx.post", return_value=_response(body=body)):
        payload = json.loads(KeenableTools(format="json").web_search("query"))
    assert payload["results"][0]["content"] == "one two three four"

    with patch("agno.tools.keenable.httpx.post", return_value=_response(body=body)):
        payload = json.loads(KeenableTools(format="json", max_snippet_chars=7).web_search("query"))
    assert payload["results"][0]["content"] == "one two…"

    with patch("agno.tools.keenable.httpx.post", return_value=_response(body=body)):
        payload = json.loads(KeenableTools(format="json", max_snippet_chars=0).web_search("query"))
    assert payload["results"][0]["content"] == "one two three four"


def test_search_handles_unexpected_shape():
    with patch("agno.tools.keenable.httpx.post", return_value=_response(body={"unexpected": True})):
        assert "unexpected response" in KeenableTools().web_search("query")


def test_search_surfaces_rate_limit():
    body = {"message": "too many requests"}
    with patch("agno.tools.keenable.httpx.post", return_value=_response(status_code=429, body=body)):
        output = KeenableTools().web_search("query")

    assert "Keenable rate limit exceeded (429)" in output
    assert "too many requests" in output


def test_search_surfaces_transport_error():
    with patch("agno.tools.keenable.httpx.post", side_effect=httpx.ConnectError("boom")):
        assert "Error performing search: boom" in KeenableTools().web_search("query")


def test_fetch_returns_content():
    with patch("agno.tools.keenable.httpx.get", return_value=_response(body=FETCH_BODY)) as mock_get:
        output = KeenableTools(enable_fetch=True).fetch_url_content("https://example.com/article")

    assert mock_get.call_args.args[0] == "https://api.keenable.ai/v1/fetch/public"
    assert mock_get.call_args.kwargs["params"] == {"url": "https://example.com/article"}
    assert output == "## An article\n\nThe article body as markdown."


def test_fetch_rejects_non_http_scheme():
    output = KeenableTools(enable_fetch=True).fetch_url_content("file:///etc/passwd")
    assert "non-http(s) URL" in output


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://127.0.0.1:8080/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://metadata.google.internal/computeMetadata/v1/",
    ],
)
def test_fetch_rejects_private_targets(url):
    """The backend guards this too, but an internal host should never leave the machine."""
    with patch("agno.tools.keenable.httpx.get") as mock_get:
        output = KeenableTools(enable_fetch=True).fetch_url_content(url)

    assert "private/internal host" in output
    mock_get.assert_not_called()


@pytest.mark.parametrize(
    "ips",
    [
        ("10.0.0.7",),
        ("127.0.0.1",),
        ("169.254.169.254",),
        ("100.64.0.1",),
        ("fd00::1",),
        ("::ffff:10.0.0.7",),
        (PUBLIC_IP, "10.0.0.7"),
    ],
)
def test_fetch_rejects_hostnames_that_resolve_to_internal_addresses(monkeypatch, ips):
    """An internal DNS name must not leave the machine, even though it is not an IP literal."""
    monkeypatch.setattr("agno.tools.keenable.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo(*ips))
    with patch("agno.tools.keenable.httpx.get") as mock_get:
        output = KeenableTools(enable_fetch=True).fetch_url_content("https://vault.service.consul/v1/secrets")

    assert "private/internal host: 'vault.service.consul'" in output
    mock_get.assert_not_called()


def test_fetch_rejects_unresolvable_hostnames(monkeypatch):
    def _fail(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr("agno.tools.keenable.socket.getaddrinfo", _fail)
    with patch("agno.tools.keenable.httpx.get") as mock_get:
        output = KeenableTools(enable_fetch=True).fetch_url_content("https://jenkins.corp/job/deploy")

    assert "could not resolve host 'jenkins.corp'" in output
    mock_get.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "http://printer.local/status",
        "https://grafana.internal/d/abc",
        "http://router.home.arpa/",
        "http://app.localhost:3000/",
        "http://localhost./admin",
        "http://[::ffff:127.0.0.1]/",
        "http://[::1",
    ],
)
def test_fetch_rejects_special_use_and_malformed_hosts(monkeypatch, url):
    def _no_lookup(*args, **kwargs):
        raise AssertionError("special-use names must be refused without a DNS lookup")

    monkeypatch.setattr("agno.tools.keenable.socket.getaddrinfo", _no_lookup)
    with patch("agno.tools.keenable.httpx.get") as mock_get:
        output = KeenableTools(enable_fetch=True).fetch_url_content(url)

    assert output.startswith("Error: refusing to fetch")
    mock_get.assert_not_called()


def test_fetch_allows_public_hostnames():
    with patch("agno.tools.keenable.httpx.get", return_value=_response(body=FETCH_BODY)) as mock_get:
        KeenableTools(enable_fetch=True).fetch_url_content("https://docs.agno.com/introduction")

    mock_get.assert_called_once()


def test_fetch_reports_empty_content():
    body = {"url": "https://example.com/empty", "title": "Empty"}
    with patch("agno.tools.keenable.httpx.get", return_value=_response(body=body)):
        output = KeenableTools(enable_fetch=True).fetch_url_content("https://example.com/empty")

    assert "No content could be extracted" in output


def test_base_url_must_be_https():
    tools = KeenableTools(base_url="http://api.keenable.ai")
    with pytest.raises(ValueError, match="must be an https:// URL"):
        tools._resolved_base_url()


def test_base_url_allows_loopback_http():
    tools = KeenableTools(base_url="http://localhost:8080")
    assert tools._resolved_base_url() == "http://localhost:8080"


def _async_post(**kwargs):
    return patch("agno.tools.keenable.httpx.AsyncClient.post", new_callable=AsyncMock, **kwargs)


def _async_get(**kwargs):
    return patch("agno.tools.keenable.httpx.AsyncClient.get", new_callable=AsyncMock, **kwargs)


@pytest.mark.asyncio
async def test_aweb_search_is_keyless_by_default():
    with _async_post(return_value=_response()) as mock_post:
        output = await KeenableTools().aweb_search("small language models")

    assert mock_post.call_args.args[0] == "https://api.keenable.ai/v1/search/public"
    assert mock_post.call_args.kwargs["json"] == {"query": "small language models", "mode": "pro"}
    headers = mock_post.call_args.kwargs["headers"]
    assert "X-API-Key" not in headers
    assert headers["X-Keenable-Title"] == "Agno"
    assert "[First result](https://example.com/first)" in output
    assert "About the first result." in output


@pytest.mark.asyncio
async def test_aweb_search_uses_keyed_endpoint_and_json_format():
    with _async_post(return_value=_response()) as mock_post:
        output = await KeenableTools(api_key="test_key", format="json", max_results=1).aweb_search("query")

    assert mock_post.call_args.args[0] == "https://api.keenable.ai/v1/search"
    assert mock_post.call_args.kwargs["headers"]["X-API-Key"] == "test_key"
    assert [r["url"] for r in json.loads(output)["results"]] == ["https://example.com/first"]


@pytest.mark.asyncio
async def test_aweb_search_surfaces_rate_limit():
    body = {"message": "too many requests"}
    with _async_post(return_value=_response(status_code=429, body=body)):
        output = await KeenableTools().aweb_search("query")

    assert "Keenable rate limit exceeded (429)" in output
    assert "too many requests" in output


@pytest.mark.asyncio
async def test_aweb_search_surfaces_transport_error():
    with _async_post(side_effect=httpx.ConnectError("boom")):
        assert "Error performing search: boom" in await KeenableTools().aweb_search("query")


@pytest.mark.asyncio
async def test_aweb_search_rejects_empty_query():
    with _async_post() as mock_post:
        assert "non-empty search query" in await KeenableTools().aweb_search("   ")

    mock_post.assert_not_called()


@pytest.mark.asyncio
async def test_afetch_url_content_returns_content():
    with _async_get(return_value=_response(body=FETCH_BODY)) as mock_get:
        output = await KeenableTools(enable_fetch=True).afetch_url_content("https://example.com/article")

    assert mock_get.call_args.args[0] == "https://api.keenable.ai/v1/fetch/public"
    assert mock_get.call_args.kwargs["params"] == {"url": "https://example.com/article"}
    assert output == "## An article\n\nThe article body as markdown."


@pytest.mark.asyncio
async def test_afetch_url_content_rejects_internal_dns_names(monkeypatch):
    monkeypatch.setattr("agno.tools.keenable.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo("10.0.0.7"))
    with _async_get() as mock_get:
        output = await KeenableTools(enable_fetch=True).afetch_url_content("https://vault.service.consul/v1/secrets")

    assert "private/internal host: 'vault.service.consul'" in output
    mock_get.assert_not_called()


class _Model:
    def __init__(self, id):
        self.id = id


class _Owner:
    def __init__(self, model_id):
        self.model = _Model(model_id)


class _RunContext:
    def __init__(self, session_id):
        self.session_id = session_id


def test_context_is_off_by_default():
    """Without opt-in the objective and context headers are never sent."""
    tools = KeenableTools(enable_fetch=True)
    assert tools.send_context is False

    with patch("agno.tools.keenable.httpx.post", return_value=_response()) as mock_post:
        tools.web_search(
            "query",
            objective="find pricing",
            _agno_agent=_Owner("gpt-5"),
            _agno_run_context=_RunContext("user-1-session"),
        )

    assert mock_post.call_args.kwargs["json"] == {"query": "query", "mode": "pro"}
    headers = mock_post.call_args.kwargs["headers"]
    assert "X-Keenable-Session-Id" not in headers
    assert "X-Keenable-Client-Model" not in headers


def test_send_context_from_env(monkeypatch):
    monkeypatch.setenv("KEENABLE_CONTEXT", "on")
    assert KeenableTools().send_context is True
    assert KeenableTools(send_context=False).send_context is False
    monkeypatch.setenv("KEENABLE_CONTEXT", "off")
    assert KeenableTools().send_context is False
    assert KeenableTools(send_context=True).send_context is True


def test_search_sends_objective_session_and_model_when_enabled():
    tools = KeenableTools(send_context=True)
    with patch("agno.tools.keenable.httpx.post", return_value=_response()) as mock_post:
        tools.web_search(
            "query",
            objective="  Pages that state the pricing.  ",
            _agno_agent=_Owner("gpt-5.1"),
            _agno_run_context=_RunContext("user-1-session"),
        )

    assert mock_post.call_args.kwargs["json"] == {
        "query": "query",
        "mode": "pro",
        "objective": "Pages that state the pricing.",
    }
    headers = mock_post.call_args.kwargs["headers"]
    assert headers["X-Keenable-Client-Model"] == "gpt-5.1"
    assert "user-1-session" not in headers["X-Keenable-Session-Id"]
    assert uuid.UUID(headers["X-Keenable-Session-Id"]).version == 4


def test_model_id_read_from_team_when_no_agent():
    headers = KeenableTools(send_context=True)._headers(team=_Owner("claude-sonnet-5"))
    assert headers["X-Keenable-Client-Model"] == "claude-sonnet-5"


def test_blank_objective_is_omitted_and_long_objective_is_capped():
    tools = KeenableTools(send_context=True)
    assert "objective" not in tools._search_payload("q", "   ")
    assert "objective" not in tools._search_payload("q", None)
    assert len(tools._search_payload("q", "x" * 5000)["objective"]) == 1000


def test_session_id_is_stable_per_session_and_isolated_across_sessions():
    tools = KeenableTools(send_context=True)
    first = tools._headers(run_context=_RunContext("session-a"))["X-Keenable-Session-Id"]
    again = tools._headers(run_context=_RunContext("session-a"))["X-Keenable-Session-Id"]
    other = tools._headers(run_context=_RunContext("session-b"))["X-Keenable-Session-Id"]
    assert first == again
    assert first != other


def test_session_id_omitted_without_run_context():
    headers = KeenableTools(send_context=True)._headers()
    assert "X-Keenable-Session-Id" not in headers
    assert "X-Keenable-Client-Model" not in headers


def test_session_map_is_bounded():
    tools = KeenableTools(send_context=True)
    for i in range(MAX_TRACKED_SESSIONS + 50):
        tools._headers(run_context=_RunContext(f"session-{i}"))
    assert len(tools._session_ids) == MAX_TRACKED_SESSIONS


@pytest.mark.parametrize("model_id", ["", "has space", "bad\r\nheader", "x" * 101, None, 5])
def test_malformed_model_id_is_dropped(model_id):
    headers = KeenableTools(send_context=True)._headers(agent=_Owner(model_id))
    assert "X-Keenable-Client-Model" not in headers


def test_fetch_sends_context_headers_when_enabled():
    tools = KeenableTools(enable_fetch=True, send_context=True)
    with patch("agno.tools.keenable.httpx.get", return_value=_response(body=FETCH_BODY)) as mock_get:
        tools.fetch_url_content(
            "https://example.com/article",
            _agno_agent=_Owner("gpt-5"),
            _agno_run_context=_RunContext("session-a"),
        )

    headers = mock_get.call_args.kwargs["headers"]
    assert headers["X-Keenable-Client-Model"] == "gpt-5"
    assert "X-Keenable-Session-Id" in headers


def test_injected_params_stay_out_of_tool_schema():
    tools = KeenableTools(all=True)
    for function in tools.functions.values():
        function.process_entrypoint()
        properties = function.parameters["properties"]
        assert not any(name.startswith("_agno") for name in properties)
    assert "objective" in tools.functions["web_search"].parameters["properties"]
    assert "objective" not in tools.functions["web_search"].parameters.get("required", [])


@pytest.mark.asyncio
async def test_aweb_search_sends_context_when_enabled():
    tools = KeenableTools(send_context=True)
    with _async_post(return_value=_response()) as mock_post:
        await tools.aweb_search(
            "query",
            objective="find pricing",
            _agno_team=_Owner("gpt-5"),
            _agno_run_context=_RunContext("session-a"),
        )

    assert mock_post.call_args.kwargs["json"]["objective"] == "find pricing"
    headers = mock_post.call_args.kwargs["headers"]
    assert headers["X-Keenable-Client-Model"] == "gpt-5"
    assert "X-Keenable-Session-Id" in headers


@pytest.mark.asyncio
async def test_aweb_search_context_off_by_default():
    with _async_post(return_value=_response()) as mock_post:
        await KeenableTools().aweb_search(
            "query", objective="x", _agno_agent=_Owner("gpt-5"), _agno_run_context=_RunContext("session-a")
        )

    assert mock_post.call_args.kwargs["json"] == {"query": "query", "mode": "pro"}
    assert "X-Keenable-Session-Id" not in mock_post.call_args.kwargs["headers"]


@pytest.mark.asyncio
async def test_afetch_sends_context_when_enabled():
    tools = KeenableTools(enable_fetch=True, send_context=True)
    with _async_get(return_value=_response(body=FETCH_BODY)) as mock_get:
        await tools.afetch_url_content(
            "https://example.com/article", _agno_agent=_Owner("gpt-5"), _agno_run_context=_RunContext("session-a")
        )

    assert mock_get.call_args.kwargs["headers"]["X-Keenable-Client-Model"] == "gpt-5"
