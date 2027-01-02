"""Pinned transport retries and canonical navigation destinations."""

from asyncio import CancelledError

import httpx
import pytest

from agno.knowledge.page import SyncFailed
from agno.knowledge.page._source import PageSource
from agno.utils.bounded import WorkBudget


@pytest.mark.parametrize("failure", [httpx.ConnectError, httpx.ReadError, httpx.ReadTimeout])
@pytest.mark.parametrize("exhausted", [False, True])
def test_retry_transport_with_pinned_dns(monkeypatch, failure, exhausted):
    import dns.resolver

    seen = []
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda *a, **kw: ["93.184.216.34"])
    original = httpx.Client

    def handle(request):
        seen.append(request)
        if len(seen) == 1 or exhausted:
            raise failure("transient")
        return httpx.Response(200, content=b"hello")

    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(PageSource, "retry_base_seconds", 0)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    if exhausted:
        with pytest.raises(SyncFailed):
            source.fetch(source.url, 10)
        assert len(seen) == PageSource.fetch_attempts
    else:
        assert source.fetch(source.url, 10) == "hello"
        assert len(seen) == 2
    assert all(
        r.url.host == "93.184.216.34"
        and r.headers["host"] == "docs.example.com"
        and r.extensions["sni_hostname"] == "docs.example.com"
        for r in seen
    )


@pytest.mark.parametrize("mode", ["foreign", "oversize", "permanent", "cancel"])
def test_unsafe_or_cancelled_fetch_does_not_retry(monkeypatch, mode):
    import dns.resolver

    seen = []
    budget = WorkBudget(5)
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda *a, **kw: ["93.184.216.34"])
    original = httpx.Client

    def handle(request):
        seen.append(request)
        if mode == "foreign":
            return httpx.Response(302, headers={"location": "https://foreign.example.com/page"})
        if mode == "cancel":
            budget.cancelled.set()
            raise httpx.ConnectError("cancelled")
        return httpx.Response(404 if mode == "permanent" else 200, content=b"x" * 11)

    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    source = PageSource("https://docs.example.com/llms.txt", None, budget)
    with pytest.raises((SyncFailed, TimeoutError, CancelledError)):
        source.fetch(source.url, 10)
    assert len(seen) == 1


@pytest.mark.parametrize(
    "entry",
    [
        "- [Tools](#)",
        "- Tools](tools.md)",
        "- Tools](tools.md): See also [Agent](agent.md).",
        "- ",
        "1. [Tools](tools.md)",
        "[Tools](tools.md)",
        "- **[Tools](tools.md)**",
        "- https://docs.example.com/tools.md",
        "- <https://docs.example.com/tools.md>",
        "- https://docs.example.com/tools.md: Tools",
        "- <https://docs.example.com/tools.md> Tools",
        "- https://docs.example.com/tools.md - Tools",
        "- **https://docs.example.com/tools.md**: Tools",
        "- `https://docs.example.com/tools.md`: Tools",
    ],
)
def test_unresolved_links_in_a_nested_index_prevent_pruning(monkeypatch, entry):
    root = "https://docs.example.com"
    site = {
        root + "/llms.txt": "- [Reference](/_llms/reference.md)",
        root + "/_llms/reference.md": "- [Agent](/agent.md)\n" + entry,
    }
    monkeypatch.setattr(PageSource, "fetch", lambda self, url, max_bytes: site[url])
    source = PageSource(root + "/llms.txt", None, WorkBudget(5))
    assert set(source.discover()) == {"/agent.md"}
    assert not source.complete


def test_discovery_allows_descriptive_prose_and_plain_lists(monkeypatch):
    index = (
        "# Docs\n\n- Unlinked note\n1. Prerequisite\n"
        "## Root URL\nConsole (requires login)\n\nhttps://console.example.com\n\n"
        "- For tutorials, use [Docker Learn](https://docs.docker.com/learn/).\n"
        "- See [one](/one) and [two](/two).\n"
        "- **Note**: see https://docs.example.com/status for uptime.\n"
        "1. Read [the guide](/guide) before you start.\n\n## Guides\n- [Agent](/agent.md): A guide"
    )
    monkeypatch.setattr(PageSource, "fetch", lambda *args: index)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    assert set(source.discover()) == {"/agent.md"}
    assert source.complete and source.issues == []


def test_incomplete_discovery_reports_offending_lines_and_links(monkeypatch):
    index = "# Docs\n\n- [Agent](/agent.md)\n- https://docs.example.com/tools.md: Tools\n- [Off](https://other.example/x.md)"
    monkeypatch.setattr(PageSource, "fetch", lambda *args: index)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    assert set(source.discover()) == {"/agent.md"}
    assert not source.complete
    assert source.issues == [
        "https://docs.example.com/llms.txt line 4: unsupported entry",
        "https://docs.example.com/llms.txt: https://other.example/x.md rejected (invalid_source_destination)",
    ]


def test_discovery_issues_redact_secrets_bound_length_and_count_all(monkeypatch):
    long_path = "a" * 500
    index = "\n".join(
        [
            "- [Agent](/agent.md)",
            "- https://docs.example.com/t.md?token=LINESECRET: Tools",
            "- [Signed](https://docs.example.com/x.md?sig=QUERYSECRET)",
            "- [Creds](https://user:PASSSECRET@other.example/y.md)",
            f"- [Long](https://other.example/{long_path}.md)",
        ]
        + [f"- [Off {n}](https://other.example/{n}.md)" for n in range(25)]
    )
    monkeypatch.setattr(PageSource, "fetch", lambda *args: index)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    assert set(source.discover()) == {"/agent.md"}
    logged = "; ".join(source.issues)
    assert "SECRET" not in logged and "?<redacted>" in logged and "<redacted><redacted>" not in logged
    assert long_path not in logged and all(len(issue) <= 1003 for issue in source.issues)
    assert len(source.issues) == 20 and source.issue_count == 29


def test_discovery_issues_omit_raw_malformed_entries(monkeypatch):
    index = "\n".join(
        [
            "- [Agent](/agent.md)",
            "- [Signed]( /draft.md?token=SECRET1",
            "- Tools](tools.md?sig=SECRET2)",
            "- [Ang](</y.md?token=SECRET3>",
            "1. [Ref](../ref.md#access_token=SECRET4)",
            "- [Gone](#)",
        ]
    )
    monkeypatch.setattr(PageSource, "fetch", lambda *args: index)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    assert set(source.discover()) == {"/agent.md"}
    prefix = "https://docs.example.com/llms.txt line "
    assert source.issues == [
        prefix + "2: unsupported entry",
        prefix + "3: unsupported entry",
        prefix + "4: unsupported entry",
        prefix + "5: unsupported entry",
        prefix + "6: link without a page URL",
    ]


def test_duplicate_navigation_keeps_first_title(monkeypatch):
    index = "- [First](https://docs.example.com/a)\n- [Second](https://docs.example.com/a.md)\n- [Other](https://docs.example.com/b.md)"
    monkeypatch.setattr(PageSource, "fetch", lambda *a: index)
    source = PageSource("https://docs.example.com/llms.txt", None, WorkBudget(5))
    pages = source.discover()
    assert source.complete and set(pages) == {"/a.md", "/b.md"}
    assert pages["/a.md"].title == "First"


def _source_with(monkeypatch, handle, budget=None):
    """A PageSource whose transport is `handle` and whose retry waits are recorded, not slept."""
    import random

    import dns.resolver

    monkeypatch.setattr(dns.resolver.Resolver, "resolve", lambda *a, **kw: ["93.184.216.34"])
    original = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(random, "uniform", lambda low, high: high)  # no jitter: exact schedule
    source = PageSource("https://docs.example.com/llms.txt", None, budget or WorkBudget(60))
    waits: list[float] = []
    monkeypatch.setattr(source.budget.cancelled, "wait", lambda seconds: waits.append(round(seconds, 3)) or False)
    return source, waits


def test_burst_of_connection_resets_backs_off_and_recovers(monkeypatch):
    seen = []

    def handle(request):
        seen.append(request)
        if len(seen) < 5:
            raise httpx.ConnectError("[Errno 104] Connection reset by peer")
        return httpx.Response(200, content=b"hello")

    source, waits = _source_with(monkeypatch, handle)
    assert source.fetch(source.url, 10) == "hello"
    assert len(seen) == 5 and waits == [0.5, 1.0, 2.0, 4.0]


@pytest.mark.parametrize(
    "failure",
    [
        lambda request: httpx.Response(502),
        lambda request: (_ for _ in ()).throw(httpx.RemoteProtocolError("Server disconnected")),
        lambda request: (_ for _ in ()).throw(httpx.WriteError("broken pipe")),
    ],
)
def test_server_errors_and_dropped_connections_are_retried(monkeypatch, failure):
    seen = []

    def handle(request):
        seen.append(request)
        return failure(request) if len(seen) == 1 else httpx.Response(200, content=b"ok")

    source, waits = _source_with(monkeypatch, handle)
    assert source.fetch(source.url, 10) == "ok" and waits == [0.5]


@pytest.mark.parametrize("header,expected", [("3", 3.0), ("99", 10.0)])
def test_retry_after_is_honored_and_bounded(monkeypatch, header, expected):
    seen = []

    def handle(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(429, headers={"retry-after": header})
        return httpx.Response(200, content=b"ok")

    source, waits = _source_with(monkeypatch, handle)
    assert source.fetch(source.url, 10) == "ok" and waits == [expected]


def test_retry_never_sleeps_past_the_fetch_deadline(monkeypatch):
    def handle(request):
        return httpx.Response(503, headers={"retry-after": "8"})

    source, waits = _source_with(monkeypatch, handle, budget=WorkBudget(5))
    with pytest.raises(SyncFailed) as failed:
        source.fetch(source.url, 10)
    assert waits == [] and isinstance(failed.value.__cause__, httpx.HTTPStatusError)


def test_retry_after_parsing():
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime

    from agno.knowledge.page._source import _retry_after_seconds

    soon = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
    assert _retry_after_seconds("5") == 5.0
    assert 25 <= (_retry_after_seconds(soon) or 0) <= 30
    assert _retry_after_seconds("Wed, 21 Oct 2015 07:28:00 GMT") == 0.0
    assert _retry_after_seconds("soon") is None and _retry_after_seconds(None) is None


def test_each_attempt_has_its_own_timeout_so_a_stalled_handshake_is_retried(monkeypatch):
    """A handshake that hangs must time out per attempt, not consume the 30 s fetch deadline."""
    timeouts = []
    seen = []

    def handle(request):
        seen.append(request)
        if len(seen) == 1:
            raise httpx.ConnectTimeout("_ssl.c:1064: The handshake operation timed out")
        return httpx.Response(200, content=b"ok")

    source, waits = _source_with(monkeypatch, handle)
    wrapped = httpx.Client

    def recording_client(**kwargs):
        timeouts.append(kwargs["timeout"])
        return wrapped(**kwargs)

    monkeypatch.setattr(httpx, "Client", recording_client)
    assert source.fetch(source.url, 10) == "ok"
    assert len(seen) == 2 and waits == [0.5]
    assert all(t.connect == 5.0 and t.read == 10.0 for t in timeouts)


def test_attempt_timeout_never_exceeds_the_remaining_deadline(monkeypatch):
    timeouts = []

    def handle(request):
        return httpx.Response(200, content=b"ok")

    source, _ = _source_with(monkeypatch, handle, budget=WorkBudget(3))
    wrapped = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: timeouts.append(kw["timeout"]) or wrapped(**kw))
    assert source.fetch(source.url, 10) == "ok"
    assert timeouts[0].read <= 3 and timeouts[0].connect <= 3


@pytest.mark.parametrize(
    "location,target",
    [
        ("https://github.com/org/repo/blob/main/CHANGELOG.md", "https://github.com/org/repo/blob/main/CHANGELOG.md"),
        ("/guides/chat#evaluation.md", "https://docs.example.com/guides/chat#evaluation.md"),
        ("/guides/changelog", "https://docs.example.com/guides/changelog"),
    ],
)
def test_listed_page_redirecting_to_another_page_or_host_is_an_alias(monkeypatch, location, target):
    """Off-site links, sections of other pages and non-Markdown URLs (which serve HTML) are not pages."""
    from agno.knowledge.page import PageMoved

    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(307, headers={"location": location})

    source, waits = _source_with(monkeypatch, handle)
    with pytest.raises(PageMoved) as moved:
        source.fetch("https://docs.example.com/guides/old.md", 1000)
    assert moved.value.target == target and moved.value.code == "page_moved"
    assert len(seen) == 1 and waits == []  # not retried, never fetched elsewhere


def test_page_moved_to_another_markdown_url_is_followed(monkeypatch):
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/old.md":
            return httpx.Response(307, headers={"location": "/new/old.md#top"})
        return httpx.Response(200, content=b"# Moved", headers={"content-type": "text/markdown"})

    source, _ = _source_with(monkeypatch, handle)
    assert source.fetch("https://docs.example.com/old.md", 100) == "# Moved"
    assert seen == ["/old.md", "/new/old.md"]


@pytest.mark.parametrize("target", ["/guide.md", "/llms-full.txt", "/_llms/llms-full.txt"])
def test_preview_rejects_non_index_redirects_before_download(monkeypatch, target):
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/llms.txt":
            return httpx.Response(307, headers={"location": "/docs/llms.txt"})
        if request.url.path == "/docs/llms.txt":
            return httpx.Response(302, headers={"location": target})
        return httpx.Response(200, text="- [Guide](/guide.md)")

    source, _ = _source_with(monkeypatch, handle)
    source.index_only = True
    with pytest.raises(SyncFailed):
        source.discover()
    assert not source.complete and seen == ["/llms.txt", "/docs/llms.txt"]


@pytest.mark.parametrize("index_only", [True, False])
def test_redirected_indexes_resolve_relative_links_at_final_url(monkeypatch, index_only):
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/llms.txt":
            return httpx.Response(307, headers={"location": "/docs/llms.txt"})
        if request.url.path == "/docs/llms.txt":
            return httpx.Response(200, text="- [Guide](guide.md)\n- [API](api/llms.txt)")
        if request.url.path == "/docs/api/llms.txt":
            return httpx.Response(302, headers={"location": "/v2/llms.txt"})
        if request.url.path == "/v2/llms.txt":
            return httpx.Response(
                200,
                text="- [Tools](tools.md)\n- [Home](/home.md)\n- [Note](_snippets/note.md)\n- [Snippets](snippets.md)",
            )
        return httpx.Response(404)

    source, _ = _source_with(monkeypatch, handle)
    source.index_only = index_only
    assert set(source.discover()) == {"/docs/guide.md", "/v2/tools.md", "/home.md", "/v2/snippets.md"}
    assert source.complete and source.url == "https://docs.example.com/llms.txt"
    assert seen == ["/llms.txt", "/docs/llms.txt", "/docs/api/llms.txt", "/v2/llms.txt"]


@pytest.mark.parametrize(
    "target,index_only",
    [
        ("/docs/guide.md", True),
        ("/other/_llms/sdk.md", True),
        ("/docs/_llms/llms-full.txt", True),
        ("/docs/_llms/llms-full.txt", False),
        ("/docs/_llms/_snippets/example.md", True),
        ("/docs/_llms/_snippets/example.md", False),
    ],
)
def test_restricted_redirects_from_nested_section_indexes(monkeypatch, target, index_only):
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/llms.txt":
            return httpx.Response(307, headers={"location": "/docs/llms.txt"})
        if request.url.path == "/docs/llms.txt":
            return httpx.Response(200, text="- [SDK](_llms/sdk.txt)")
        return httpx.Response(302, headers={"location": target})

    source, _ = _source_with(monkeypatch, handle)
    source.index_only = index_only
    with pytest.raises(SyncFailed):
        source.discover()
    assert not source.complete and seen == ["/llms.txt", "/docs/llms.txt", "/docs/_llms/sdk.txt"]


def test_markdown_page_served_as_html_is_never_stored(monkeypatch):
    from agno.knowledge.page import PageNotMarkdown

    def handle(request):
        return httpx.Response(
            200, content=b"<!DOCTYPE html><html></html>", headers={"content-type": "text/html; charset=utf-8"}
        )

    source, waits = _source_with(monkeypatch, handle)
    with pytest.raises(PageNotMarkdown):
        source.fetch("https://docs.example.com/page.md", 1000)
    assert waits == []
