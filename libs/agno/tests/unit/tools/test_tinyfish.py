import json
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from agno.tools.tinyfish import CLIENT_NAME, FETCH_URL, MAX_FETCH_URLS, SEARCH_URL, TinyFishTools

SEARCH_BODY = {
    "results": [
        {
            "position": 1,
            "site_name": "example.com",
            "title": "First result",
            "url": "https://example.com/first",
            "snippet": "About the\nfirst result.",
            "date": "2026-12-01",
        },
        {
            "position": 2,
            "site_name": "example.org",
            "title": "Second result",
            "url": "https://example.org/second",
            "snippet": "About the second result.",
        },
        {"title": "No URL", "snippet": "Dropped."},
    ]
}

FETCH_BODY = {
    "results": [
        {"url": "https://example.com/a", "title": "Page A", "text": "# Page A\n\nBody of A."},
    ],
    "errors": [{"url": "https://example.com/missing", "error": "page_not_found"}],
}


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("TINYFISH_API_KEY", "test-key")


def _response(status_code=200, body=None):
    return httpx.Response(status_code=status_code, json=body if body is not None else SEARCH_BODY)


def test_registers_search_and_fetch_by_default():
    tools = TinyFishTools()
    assert set(tools.functions) == {"web_search", "fetch_pages"}
    assert set(TinyFishTools(enable_fetch=False).functions) == {"web_search"}
    assert set(TinyFishTools(enable_search=False, enable_fetch=False, all=True).functions) == {
        "web_search",
        "fetch_pages",
    }


def test_search_sends_query_filters_and_headers():
    tools = TinyFishTools(location="US", language="en", include_domains=[" a.com ", ""], exclude_domains=["b.org"])
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response()) as get:
        tools.web_search("agent search")

    assert get.call_args.args == (SEARCH_URL,)
    assert get.call_args.kwargs["params"] == {
        "query": "agent search",
        "location": "US",
        "language": "en",
        "include_domains": "a.com",
        "exclude_domains": "b.org",
    }
    headers = get.call_args.kwargs["headers"]
    assert headers["X-API-Key"] == "test-key"
    assert headers["X-TF-Client-Name"] == CLIENT_NAME


def test_search_markdown_output():
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response()):
        out = TinyFishTools().web_search("agent search")

    assert out.startswith("# agent search")
    assert "### [First result](https://example.com/first)" in out
    assert "*2026-12-01*" in out
    assert "About the first result." in out
    assert "No URL" not in out


def test_search_json_output_respects_max_results():
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response()):
        out = TinyFishTools(format="json").web_search("q", max_results=1)

    data = json.loads(out)
    assert data["query"] == "q"
    assert data["results"] == [
        {
            "title": "First result",
            "url": "https://example.com/first",
            "snippet": "About the first result.",
            "date": "2026-12-01",
        }
    ]


def test_snippet_is_truncated():
    body = {"results": [{"title": "t", "url": "https://example.com", "snippet": "x" * 50}]}
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response(body=body)):
        out = TinyFishTools(format="json", max_snippet_chars=10).web_search("q")

    assert json.loads(out)["results"][0]["snippet"] == "x" * 10 + "…"


@pytest.mark.parametrize("query", ["", "   "])
def test_empty_query_makes_no_request(query):
    with patch("agno.tools.tinyfish.httpx.get") as get:
        out = TinyFishTools().web_search(query)

    get.assert_not_called()
    assert out.startswith("Error: a non-empty search query")


def test_missing_key_makes_no_request(monkeypatch):
    monkeypatch.delenv("TINYFISH_API_KEY")
    with patch("agno.tools.tinyfish.httpx.get") as get, patch("agno.tools.tinyfish.httpx.post") as post:
        tools = TinyFishTools()
        search = tools.web_search("q")
        fetch = tools.fetch_pages(["https://example.com"])

    get.assert_not_called()
    post.assert_not_called()
    assert "TINYFISH_API_KEY is not set" in search
    assert "TINYFISH_API_KEY is not set" in fetch


@pytest.mark.parametrize(
    "status, body, expected",
    [
        (
            401,
            {"error": {"code": "UNAUTHORIZED", "message": "Invalid API key"}},
            "TinyFish authentication failed (401): Invalid API key",
        ),
        (429, {"error": {"code": "RATE_LIMITED"}}, "TinyFish rate limit exceeded (429): RATE_LIMITED"),
        (500, {}, "TinyFish API error (500)"),
    ],
)
def test_http_errors_are_returned(status, body, expected):
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response(status, body)):
        assert TinyFishTools().web_search("q") == expected


def test_network_error_is_returned():
    with patch("agno.tools.tinyfish.httpx.get", side_effect=httpx.ConnectError("refused")):
        assert TinyFishTools().web_search("q") == "Error performing search: refused"


def test_malformed_search_response():
    with patch("agno.tools.tinyfish.httpx.get", return_value=_response(body={"data": []})):
        assert "unexpected response" in TinyFishTools().web_search("q")


def test_fetch_posts_urls_and_formats_pages_and_errors():
    urls = ["https://example.com/a", "https://example.com/missing", "https://example.com/a"]
    with patch("agno.tools.tinyfish.httpx.post", return_value=_response(body=FETCH_BODY)) as post:
        out = TinyFishTools().fetch_pages(urls)

    assert post.call_args.args == (FETCH_URL,)
    assert post.call_args.kwargs["json"] == {
        "urls": ["https://example.com/a", "https://example.com/missing"],
        "format": "markdown",
    }
    assert post.call_args.kwargs["headers"]["X-TF-Client-Name"] == CLIENT_NAME
    assert "## Page A\n\nSource: https://example.com/a\n\n# Page A\n\nBody of A." in out
    assert "## https://example.com/missing\n\nError: could not read this page (page_not_found)." in out


def test_fetch_json_output():
    with patch("agno.tools.tinyfish.httpx.post", return_value=_response(body=FETCH_BODY)):
        data = json.loads(TinyFishTools(format="json").fetch_pages(["https://example.com/a"]))

    assert data["pages"][0]["content"] == "# Page A\n\nBody of A."
    assert data["errors"] == [{"url": "https://example.com/missing", "error": "page_not_found"}]


def test_fetch_accepts_a_single_url_string():
    with patch("agno.tools.tinyfish.httpx.post", return_value=_response(body=FETCH_BODY)) as post:
        TinyFishTools().fetch_pages("https://example.com/a")  # type: ignore[arg-type]

    assert post.call_args.kwargs["json"]["urls"] == ["https://example.com/a"]


@pytest.mark.parametrize("urls", [[], ["example.com"], ["file:///etc/passwd"], ["https://[bad"]])
def test_fetch_rejects_bad_urls_without_a_request(urls):
    with patch("agno.tools.tinyfish.httpx.post") as post:
        out = TinyFishTools().fetch_pages(urls)

    post.assert_not_called()
    assert out.startswith("Error:")


def test_fetch_rejects_more_than_the_url_limit():
    urls = [f"https://example.com/{i}" for i in range(MAX_FETCH_URLS + 1)]
    with patch("agno.tools.tinyfish.httpx.post") as post:
        out = TinyFishTools().fetch_pages(urls)

    post.assert_not_called()
    assert f"at most {MAX_FETCH_URLS} URLs" in out


@pytest.mark.parametrize("body", [{}, {"results": None}, {"results": [], "errors": "oops"}])
def test_malformed_fetch_response(body):
    with patch("agno.tools.tinyfish.httpx.post", return_value=_response(body=body)):
        assert "unexpected response" in TinyFishTools().fetch_pages(["https://example.com/a"])


@pytest.mark.asyncio
async def test_async_search_and_fetch():
    tools = TinyFishTools()
    with patch("agno.tools.tinyfish.httpx.AsyncClient.get", new_callable=AsyncMock, return_value=_response()) as get:
        out = await tools.aweb_search("q")
    assert "### [First result](https://example.com/first)" in out
    assert get.call_args.kwargs["headers"]["X-TF-Client-Name"] == CLIENT_NAME

    with patch(
        "agno.tools.tinyfish.httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_response(body=FETCH_BODY)
    ) as post:
        out = await tools.afetch_pages(["https://example.com/a"])
    assert "## Page A" in out
    assert post.call_args.kwargs["json"]["urls"] == ["https://example.com/a"]
