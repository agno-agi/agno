import json
import socket
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from agno.tools.desearch import DesearchTools

PUBLIC_IP = "93.184.215.14"

WEB_SEARCH_BODY = {
    "data": [
        {
            "title": "Agno Documentation",
            "link": "https://docs.agno.com/introduction",
            "snippet": "Build multi-agent   systems\nwith   Agno.",
        },
        {
            "title": "Agno GitHub",
            "link": "https://github.com/agno-agi/agno",
            "snippet": "",
            "highlights": ["Open-source agent framework."],
        },
    ]
}

AI_SEARCH_BODY = {
    "results": [
        {
            "url": "https://example.com/agents",
            "title": "Modern Agent Frameworks",
            "published_date": "2026-11-01",
            "highlights": ["Agents use tools and memory\n\nto solve tasks."],
        },
        {
            "url": "https://example.com/rag",
            "title": "Hybrid RAG Guide",
            "published_date": None,
            "highlights": ["Combine BM25 and vector retrieval."],
        },
    ],
    "summary": None,
    "meta": {"notices": []},
    "cost_usd": 0.01,
    "usage_count": 10,
    "service": "Search",
    "currency": "USD",
}

AI_SEARCH_WITH_SUMMARY_BODY = {
    **AI_SEARCH_BODY,
    "summary": {
        "text": "Agents combine tools, memory, and retrieval [1][2].",
        "citations": [
            {"index": 1, "url": "https://example.com/agents", "title": "Modern Agent Frameworks"},
            {"index": 2, "url": "https://example.com/rag", "title": "Hybrid RAG Guide"},
        ],
    },
}

X_SEARCH_BODY = [
    {
        "id": "1890001",
        "text": "Shipping  new\nagent workflows today!",
        "created_at": "2026-11-15T10:30:00Z",
        "url": "https://x.com/alice/status/1890001",
        "like_count": 42,
        "retweet_count": 7,
        "reply_count": 3,
        "quote_count": 1,
        "view_count": 1200,
        "user": {"name": "Alice Dev", "username": "alice"},
    },
    {
        "id": "1890002",
        "text": "Testing search endpoints.",
        "created_at": "2026-11-14T09:00:00Z",
        "like_count": 5,
        "retweet_count": 0,
        "reply_count": 1,
        "quote_count": 0,
        "user": {"name": "Bob", "username": "bob"},
    },
]


def _addrinfo(*ips: str):
    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ips]


@pytest.fixture(autouse=True)
def clear_env(monkeypatch):
    monkeypatch.delenv("DESEARCH_API_KEY", raising=False)
    monkeypatch.delenv("DESEARCH_API_URL", raising=False)


@pytest.fixture(autouse=True)
def resolve_public(monkeypatch):
    """Resolve hostnames to a public IP so tests never touch real DNS."""
    monkeypatch.setattr("agno.tools.desearch.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo(PUBLIC_IP))


def _response(status_code=200, body=None, text=None, headers=None):
    if text is not None:
        return httpx.Response(status_code=status_code, text=text, headers=headers)
    return httpx.Response(status_code=status_code, json=body, headers=headers)


def _async_get(**kwargs):
    return patch("agno.tools.desearch.httpx.AsyncClient.get", new_callable=AsyncMock, **kwargs)


def _async_post(**kwargs):
    return patch("agno.tools.desearch.httpx.AsyncClient.post", new_callable=AsyncMock, **kwargs)


# ============================================================================
# INITIALIZATION & REGISTRATION
# ============================================================================


def test_init_with_explicit_api_key_and_defaults():
    tools = DesearchTools(api_key="test_key")
    assert tools.api_key == "test_key"
    assert tools.base_url == "https://api.desearch.ai"
    assert tools.name == "desearch_tools"
    assert tools.format == "markdown"
    assert tools.max_results == 5
    assert tools.include_summary is False


def test_init_from_env_vars(monkeypatch):
    monkeypatch.setenv("DESEARCH_API_KEY", "env_key")
    monkeypatch.setenv("DESEARCH_API_URL", "https://custom.desearch.ai/")
    tools = DesearchTools()
    assert tools.api_key == "env_key"
    assert tools.base_url == "https://custom.desearch.ai"


def test_init_rejects_non_https_base_url():
    with pytest.raises(ValueError, match="must be an https:// URL"):
        DesearchTools(api_key="test_key", base_url="http://api.desearch.ai")

    with pytest.raises(ValueError, match="must be an https:// URL"):
        DesearchTools(api_key="test_key", base_url="http://localhost:8080")


def test_init_rejects_invalid_format():
    with pytest.raises(ValueError, match="Unsupported format"):
        DesearchTools(api_key="test_key", format="xml")  # type: ignore[arg-type]


def test_init_missing_api_key_logs_error_and_blocks_requests():
    with patch("agno.tools.desearch.log_error") as mock_log_error:
        tools = DesearchTools(all=True)

    mock_log_error.assert_called_once()
    with patch("agno.tools.desearch.httpx.get") as mock_get, patch("agno.tools.desearch.httpx.post") as mock_post:
        assert "DESEARCH_API_KEY is not set" in tools.web_search("agno")
        assert "DESEARCH_API_KEY is not set" in tools.ai_search("agno")
        assert "DESEARCH_API_KEY is not set" in tools.extract_url("https://example.com")
        assert "DESEARCH_API_KEY is not set" in tools.x_search("agno")

    mock_get.assert_not_called()
    mock_post.assert_not_called()


def test_toolkit_registers_functions_and_async_variants_by_flag():
    default_tools = DesearchTools(api_key="k")
    assert list(default_tools.functions.keys()) == ["web_search", "ai_search"]
    assert list(default_tools.async_functions.keys()) == ["web_search", "ai_search"]

    optional_only = DesearchTools(
        api_key="k",
        enable_web_search=False,
        enable_ai_search=False,
        enable_extract=True,
        enable_x_search=True,
    )
    assert list(optional_only.functions.keys()) == ["extract_url", "x_search"]
    assert list(optional_only.async_functions.keys()) == ["extract_url", "x_search"]

    all_tools = DesearchTools(api_key="k", all=True)
    assert list(all_tools.functions.keys()) == ["web_search", "ai_search", "extract_url", "x_search"]
    assert list(all_tools.async_functions.keys()) == ["web_search", "ai_search", "extract_url", "x_search"]


# ============================================================================
# WEB SEARCH
# ============================================================================


def test_web_search_markdown_and_headers():
    tools = DesearchTools(api_key="secret_desearch_key")
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=WEB_SEARCH_BODY)) as mock_get:
        output = tools.web_search("agno framework", max_results=2)

    assert mock_get.call_args.args[0] == "https://api.desearch.ai/web"
    assert mock_get.call_args.kwargs["params"] == {"query": "agno framework"}
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "secret_desearch_key"
    assert mock_get.call_args.kwargs["timeout"] == 30
    assert output.startswith("# agno framework")
    assert "### [Agno Documentation](https://docs.agno.com/introduction)" in output
    # Whitespace collapsed from newlines/multiple spaces
    assert "Build multi-agent systems with Agno." in output
    # Falls back to highlights when snippet is empty
    assert "Open-source agent framework." in output


def test_web_search_json_and_max_results():
    tools = DesearchTools(api_key="k", format="json", max_results=1)
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=WEB_SEARCH_BODY)):
        output = tools.web_search("agno")

    payload = json.loads(output)
    assert payload["query"] == "agno"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["link"] == "https://docs.agno.com/introduction"
    assert payload["results"][0]["snippet"] == "Build multi-agent systems with Agno."


def test_web_search_truncates_snippets_and_skips_missing_link():
    body = {
        "data": [
            {"title": "Missing link", "snippet": "ignored"},
            {"title": "Long", "link": "https://example.com", "snippet": "one\ntwo   three four"},
        ]
    }
    tools = DesearchTools(api_key="k", format="json", max_snippet_chars=7)
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=body)):
        payload = json.loads(tools.web_search("q"))

    assert len(payload["results"]) == 1
    assert payload["results"][0]["snippet"] == "one two…"

    tools_no_limit = DesearchTools(api_key="k", format="json", max_snippet_chars=0)
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=body)):
        payload_full = json.loads(tools_no_limit.web_search("q"))
    assert payload_full["results"][0]["snippet"] == "one two three four"


# ============================================================================
# AI SEARCH
# ============================================================================


def test_ai_search_without_summary():
    tools = DesearchTools(api_key="k", max_results=5)
    with patch("agno.tools.desearch.httpx.post", return_value=_response(body=AI_SEARCH_BODY)) as mock_post:
        output = tools.ai_search("agent frameworks")

    assert mock_post.call_args.args[0] == "https://api.desearch.ai/search"
    # Desearch POST /search count must be 10, 15, or 20
    assert mock_post.call_args.kwargs["json"] == {
        "query": "agent frameworks",
        "count": 10,
        "highlights": True,
        "summary": False,
    }
    assert "## Summary" not in output
    assert "### [Modern Agent Frameworks](https://example.com/agents)" in output
    assert "*Published: 2026-11-01*" in output
    assert "> Agents use tools and memory to solve tasks." in output


def test_ai_search_with_summary_and_dates_json_and_markdown():
    tools = DesearchTools(api_key="k", include_summary=True)
    with patch("agno.tools.desearch.httpx.post", return_value=_response(body=AI_SEARCH_WITH_SUMMARY_BODY)) as mock_post:
        md_out = tools.ai_search("agent frameworks", max_results=1, start_date="2026-01-01", end_date="2026-12-01")

    assert mock_post.call_args.kwargs["json"] == {
        "query": "agent frameworks",
        "count": 10,
        "highlights": True,
        "summary": True,
        "start_date": "2026-01-01",
        "end_date": "2026-12-01",
    }
    assert "## Summary" in md_out
    assert "Agents combine tools, memory, and retrieval [1][2]." in md_out
    assert "- [1] [Modern Agent Frameworks](https://example.com/agents)" in md_out
    assert "- [2] [Hybrid RAG Guide](https://example.com/rag)" in md_out
    # max_results=1 caps results while keeping summary
    assert "Modern Agent Frameworks" in md_out
    assert "### [Hybrid RAG Guide]" not in md_out

    json_tools = DesearchTools(api_key="k", format="json")
    with patch("agno.tools.desearch.httpx.post", return_value=_response(body=AI_SEARCH_WITH_SUMMARY_BODY)):
        json_out = json.loads(json_tools.ai_search("agent frameworks", max_results=2, include_summary=True))
    assert json_out["summary"]["text"] == "Agents combine tools, memory, and retrieval [1][2]."
    assert len(json_out["summary"]["citations"]) == 2
    assert len(json_out["results"]) == 2


def test_ai_search_count_buckets_and_date_validation():
    tools = DesearchTools(api_key="k")
    with patch("agno.tools.desearch.httpx.post", return_value=_response(body=AI_SEARCH_BODY)) as mock_post:
        tools.ai_search("q", max_results=12)
        assert mock_post.call_args.kwargs["json"]["count"] == 15

        tools.ai_search("q", max_results=25)
        assert mock_post.call_args.kwargs["json"]["count"] == 20

    assert "YYYY-MM-DD" in tools.ai_search("q", start_date="2026/01/01")
    assert "YYYY-MM-DD" in tools.ai_search("q", end_date="not-a-date")
    assert "start_date cannot be after end_date" in tools.ai_search("q", start_date="2026-12-01", end_date="2026-01-01")


# ============================================================================
# EXTRACT URL & SSRF / REDIRECT PROTECTION
# ============================================================================


def test_extract_url_returns_markdown():
    tools = DesearchTools(api_key="k", enable_extract=True)
    with patch(
        "agno.tools.desearch.httpx.get",
        return_value=_response(text="# Article Title\n\nBody paragraph.", headers={"content-type": "text/markdown"}),
    ) as mock_get:
        output = tools.extract_url("https://example.com/article")

    assert mock_get.call_args.args[0] == "https://api.desearch.ai/web/extract"
    assert mock_get.call_args.kwargs["params"] == {"url": "https://example.com/article", "format": "markdown"}
    assert mock_get.call_args.kwargs["follow_redirects"] is False
    assert output == "# Article Title\n\nBody paragraph."


def test_extract_url_empty_content():
    tools = DesearchTools(api_key="k", enable_extract=True)
    with patch("agno.tools.desearch.httpx.get", return_value=_response(text="   ")):
        output = tools.extract_url("https://example.com/empty")
    assert "No content could be extracted" in output


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file",
        "javascript:alert(1)",
        "http://localhost/admin",
        "http://127.0.0.1:8080/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://printer.local/status",
        "http://router.home.arpa/",
        "http://app.localhost:3000/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::1",
    ],
)
def test_extract_url_rejects_unsafe_targets(url):
    tools = DesearchTools(api_key="k", enable_extract=True)
    with patch("agno.tools.desearch.httpx.get") as mock_get:
        output = tools.extract_url(url)

    assert output.startswith("Error:")
    mock_get.assert_not_called()


def test_extract_url_rejects_dns_resolving_to_private_ip(monkeypatch):
    monkeypatch.setattr(
        "agno.tools.desearch.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo(PUBLIC_IP, "10.0.0.7")
    )
    tools = DesearchTools(api_key="k", enable_extract=True)
    with patch("agno.tools.desearch.httpx.get") as mock_get:
        output = tools.extract_url("https://internal.service.consul/secrets")

    assert "private/internal host" in output
    mock_get.assert_not_called()


def test_extract_url_rejects_unresolvable_host(monkeypatch):
    def _fail(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr("agno.tools.desearch.socket.getaddrinfo", _fail)
    tools = DesearchTools(api_key="k", enable_extract=True)
    with patch("agno.tools.desearch.httpx.get") as mock_get:
        output = tools.extract_url("https://does-not-exist.invalid/page")

    assert "could not resolve host" in output
    mock_get.assert_not_called()


def test_redirect_validation_blocks_unsafe_redirect_targets():
    tools = DesearchTools(api_key="secret_key", enable_extract=True)

    # Redirect to private IP must be refused
    redirect_to_internal = _response(status_code=302, text="", headers={"location": "https://127.0.0.1/secret"})
    with patch("agno.tools.desearch.httpx.get", return_value=redirect_to_internal) as mock_get:
        output = tools.extract_url("https://example.com/article")
    assert "private/internal host" in output
    assert mock_get.call_count == 1

    # Redirect to non-HTTPS target must be refused
    redirect_to_http = _response(status_code=301, text="", headers={"location": "http://cdn.example.com/extract"})
    with patch("agno.tools.desearch.httpx.get", return_value=redirect_to_http):
        output_http = tools.extract_url("https://example.com/article")
    assert "non-HTTPS redirect target" in output_http


def test_redirect_strips_api_key_cross_origin():
    tools = DesearchTools(api_key="secret_key", enable_extract=True)
    hop1 = _response(status_code=302, text="", headers={"location": "https://cdn.desearch.ai/extracted"})
    hop2 = _response(status_code=200, text="# Extracted", headers={"content-type": "text/markdown"})

    with patch("agno.tools.desearch.httpx.get", side_effect=[hop1, hop2]) as mock_get:
        output = tools.extract_url("https://example.com/article")

    assert output == "# Extracted"
    assert mock_get.call_count == 2
    first_headers = mock_get.call_args_list[0].kwargs["headers"]
    second_headers = mock_get.call_args_list[1].kwargs["headers"]
    assert first_headers["Authorization"] == "secret_key"
    assert "Authorization" not in second_headers


# ============================================================================
# X SEARCH
# ============================================================================


def test_x_search_markdown_and_json():
    tools = DesearchTools(api_key="k", enable_x_search=True, max_results=2)
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=X_SEARCH_BODY)) as mock_get:
        md_out = tools.x_search("agno agents", sort="Latest")

    assert mock_get.call_args.args[0] == "https://api.desearch.ai/twitter"
    assert mock_get.call_args.kwargs["params"] == {"query": "agno agents", "sort": "Latest", "count": 2}
    assert "### @alice (Alice Dev) — 2026-11-15T10:30:00Z" in md_out
    assert "Shipping new agent workflows today!" in md_out
    assert "Likes: 42 | Reposts: 7 | Replies: 3 | [View post](https://x.com/alice/status/1890001)" in md_out
    # Fallback URL constructed from username and tweet id when url is omitted
    assert "[View post](https://x.com/bob/status/1890002)" in md_out

    json_tools = DesearchTools(api_key="k", enable_x_search=True, format="json")
    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=X_SEARCH_BODY)):
        payload = json.loads(json_tools.x_search("agno agents", sort="top", max_results=1))
    assert payload["sort"] == "Top"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["like_count"] == 42


def test_x_search_rejects_invalid_sort():
    tools = DesearchTools(api_key="k", enable_x_search=True)
    assert "sort must be 'Top' or 'Latest'" in tools.x_search("agno", sort="Popular")


# ============================================================================
# ERROR, EMPTY & MALFORMED RESPONSE HANDLING
# ============================================================================


@pytest.mark.parametrize(
    ("status_code", "body", "expected"),
    [
        (401, {"detail": "Invalid API key"}, "Desearch authentication failed (401): Invalid API key"),
        (402, {"detail": "Insufficient credits"}, "Desearch insufficient credits (402): Insufficient credits"),
        (403, {"detail": "Forbidden"}, "Desearch access forbidden (403): Forbidden"),
        (
            422,
            {"detail": [{"loc": ["query"], "msg": "Field required"}]},
            "Desearch validation error (422): Field required",
        ),
        (429, {"detail": "Too many requests"}, "Desearch rate limit exceeded (429): Too many requests"),
    ],
)
def test_http_error_mapping_and_secret_redaction(status_code, body, expected):
    tools = DesearchTools(api_key="my_super_secret_key")
    with patch("agno.tools.desearch.httpx.get", return_value=_response(status_code=status_code, body=body)):
        out = tools.web_search("agno")
    assert out == expected

    # Even if an upstream error echoes the API key, it must be redacted.
    leaked_body = {"detail": "Bad key: my_super_secret_key"}
    with patch("agno.tools.desearch.httpx.get", return_value=_response(status_code=401, body=leaked_body)):
        safe_out = tools.web_search("agno")
    assert "my_super_secret_key" not in safe_out
    assert "[REDACTED]" in safe_out


def test_429_uses_retry_after_when_detail_absent():
    tools = DesearchTools(api_key="k")
    resp = _response(status_code=429, text="", headers={"retry-after": "4"})
    with patch("agno.tools.desearch.httpx.get", return_value=resp):
        out = tools.web_search("agno")
    assert "Desearch rate limit exceeded (429): Retry after 4s" == out


def test_handles_empty_and_malformed_responses():
    tools = DesearchTools(api_key="k", all=True)

    with patch("agno.tools.desearch.httpx.get", return_value=_response(body={"data": []})):
        assert tools.web_search("agno") == "No results found."

    with patch("agno.tools.desearch.httpx.get", return_value=_response(text="not json")):
        assert "non-JSON response" in tools.web_search("agno")

    with patch("agno.tools.desearch.httpx.get", return_value=_response(body={"unexpected": True})):
        assert "unexpected response" in tools.web_search("agno")

    with patch("agno.tools.desearch.httpx.post", return_value=_response(body={"results": []})):
        assert tools.ai_search("agno") == "No results found."

    with patch("agno.tools.desearch.httpx.post", return_value=_response(body={"unexpected": True})):
        assert "unexpected response" in tools.ai_search("agno")

    with patch("agno.tools.desearch.httpx.get", return_value=_response(body=[])):
        assert tools.x_search("agno") == "No results found."

    with patch("agno.tools.desearch.httpx.get", return_value=_response(body={"data": []})):
        assert tools.x_search("agno") == "No results found."

    with patch("agno.tools.desearch.httpx.get", side_effect=httpx.ConnectError("connection dropped")):
        assert "Error performing web search: connection dropped" == tools.web_search("agno")


# ============================================================================
# ASYNC VARIANTS
# ============================================================================


@pytest.mark.asyncio
async def test_aweb_search():
    tools = DesearchTools(api_key="k", format="json", max_results=1)
    with _async_get(return_value=_response(body=WEB_SEARCH_BODY)) as mock_get:
        output = await tools.aweb_search("agno")

    assert mock_get.call_args.args[0] == "https://api.desearch.ai/web"
    assert mock_get.call_args.kwargs["headers"]["Authorization"] == "k"
    payload = json.loads(output)
    assert len(payload["results"]) == 1
    assert payload["results"][0]["link"] == "https://docs.agno.com/introduction"


@pytest.mark.asyncio
async def test_aai_search():
    tools = DesearchTools(api_key="k", include_summary=True)
    with _async_post(return_value=_response(body=AI_SEARCH_WITH_SUMMARY_BODY)) as mock_post:
        output = await tools.aai_search("agents", max_results=2, start_date="2026-01-01")

    assert mock_post.call_args.args[0] == "https://api.desearch.ai/search"
    assert mock_post.call_args.kwargs["json"]["start_date"] == "2026-01-01"
    assert "## Summary" in output
    assert "Modern Agent Frameworks" in output


@pytest.mark.asyncio
async def test_aextract_url_and_ssrf_protection(monkeypatch):
    tools = DesearchTools(api_key="k", enable_extract=True)
    with _async_get(
        return_value=_response(text="# Async Markdown", headers={"content-type": "text/markdown"})
    ) as mock_get:
        output = await tools.aextract_url("https://example.com/async")

    assert output == "# Async Markdown"
    assert mock_get.call_args.kwargs["params"] == {"url": "https://example.com/async", "format": "markdown"}

    monkeypatch.setattr("agno.tools.desearch.socket.getaddrinfo", lambda *args, **kwargs: _addrinfo("10.0.0.7"))
    with _async_get() as mock_blocked:
        blocked = await tools.aextract_url("https://vault.service.consul/secret")
    assert "private/internal host" in blocked
    mock_blocked.assert_not_called()


@pytest.mark.asyncio
async def test_ax_search():
    tools = DesearchTools(api_key="k", enable_x_search=True)
    with _async_get(return_value=_response(body=X_SEARCH_BODY)) as mock_get:
        output = await tools.ax_search("agno", sort="Latest", max_results=1)

    assert mock_get.call_args.args[0] == "https://api.desearch.ai/twitter"
    assert mock_get.call_args.kwargs["params"] == {"query": "agno", "sort": "Latest", "count": 1}
    assert "@alice (Alice Dev)" in output
    assert "@bob" not in output


@pytest.mark.asyncio
async def test_async_redirect_blocks_unsafe_target():
    tools = DesearchTools(api_key="secret_key", enable_extract=True)
    redirect_to_internal = _response(status_code=302, text="", headers={"location": "https://127.0.0.1/internal"})
    with _async_get(return_value=redirect_to_internal) as mock_get:
        output = await tools.aextract_url("https://example.com/article")

    assert "private/internal host" in output
    assert mock_get.call_count == 1
