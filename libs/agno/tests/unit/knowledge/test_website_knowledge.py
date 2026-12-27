"""Website discovery and agent tools without network, storage or provider calls."""

import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

pytest.importorskip("bs4")

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.knowledge.page import PageChanged, PageRead, SyncFailed
from agno.knowledge.page._website_source import WebsitePageSource
from agno.knowledge.reader import _website_ingest as site
from agno.knowledge.reader.utils import public_fetch
from agno.utils.bounded import WorkBudget

ROOT = "https://example.org"


@pytest.fixture
def db():
    return PostgresDb(db_url="postgresql+psycopg://localhost/offline")


@pytest.fixture
def serve(monkeypatch):
    def install(routes, base=ROOT):
        seen = []

        async def fetch(url, max_bytes, *, managed, markdown):
            assert managed and max_bytes <= 2 * 1024**2
            assert url.startswith(ROOT + "/")
            path = url[len(ROOT) :]
            seen.append((path, markdown))
            body = routes.get(path, 404)
            if isinstance(body, int):
                httpx.Response(body, request=httpx.Request("GET", url)).raise_for_status()
            if isinstance(body, tuple):
                return body
            return url, body.encode(), "text/html" if body.startswith("<html") else "text/plain"

        monkeypatch.setattr(public_fetch, "_fetch", fetch)
        source = WebsitePageSource(base + "/", base, WorkBudget(10))
        return source, seen

    return install


def test_separate_collections_and_stable_storage(db):
    website = WebsiteKnowledge(db=db, url=ROOT)
    docs = DocsKnowledge(db=db, url=ROOT)
    assert isinstance(website, Knowledge) and not isinstance(website, DocsKnowledge)
    assert website.index_url == ROOT + "/" and docs.index_url == ROOT + "/llms.txt"
    assert website.id == WebsiteKnowledge(db=db, url=ROOT + "/llms.txt").id != docs.id
    assert website.page_store.namespace != docs.page_store.namespace
    assert website.vector_db.table_name != docs.vector_db.table_name
    with pytest.raises(ValueError, match="Managed pages"):
        website.ingest(url=ROOT)
    with pytest.raises(ValueError, match="page_store"):
        Knowledge().read_tool()


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost",
        "https://127.0.0.1",
        "https://host.local",
        "https://user@example.org",
        ROOT + "?key=1",
        ROOT + "#here",
    ],
)
def test_invalid_roots(db, url):
    with pytest.raises(ValueError):
        WebsiteKnowledge(db=db, url=url)


def test_union_nested_indexes_dedup_and_markdown_only(serve):
    source, seen = serve(
        {
            "/llms.txt": "- [More](/_llms/more.txt)\n- [External](https://docs.example.org/llms.txt)\n- [Private](https://127.0.0.1/)\n- [Other](/private?token=secret)",
            "/_llms/more.txt": "- [Loop](/llms.txt)\n- [Setup](/start.md)\n- [Duplicate](/start.md#example)",
            "/sitemap.md": r"- [Product \[new\]](/product.md)",
            "/robots.txt": "Sitemap: /nested.xml",
            "/nested.xml": "<sitemapindex><sitemap><loc>/part.xml</loc></sitemap></sitemapindex>",
            "/part.xml": "<urlset><url><loc>/product/</loc></url><url><loc>/product/index.html</loc></url><url><loc>/info</loc></url></urlset>",
            "/start.md": "# Get started\n\nDo this first.",
            "/product.md": "# Product\n\n## Options\n\nChoose one.",
            "/info": (ROOT + "/info", b"# Information\n\nDetails", "text/markdown"),
        }
    )
    pages = source.discover()
    assert source.complete and set(pages) == {"/index.md", "/start.md.md", "/product.md", "/info.md"}
    assert pages["/product.md"].title == "Product [new]"
    assert pages["/product.md"].citation_url == ROOT + "/product/"
    assert pages["/product.md"].url == ROOT + "/product.md"
    start, text = source.fetch_page(pages["/start.md.md"], 2000)
    assert start.url == start.citation_url == ROOT + "/start.md" and start.title == "Get started"
    info, text = source.fetch_page(pages["/info.md"], 2000)
    assert info.title == "Information" and text.startswith("# Information")
    assert seen.count(("/llms.txt", False)) == 1 and ("/info", True) in seen
    assert not any("?" in target or "#" in target for target, _ in seen)


def test_html_navigation_and_malformed_index(serve):
    source, seen = serve(
        {
            "/sitemap.xml": "<invalid>",
            "/": '<html><nav><a href="/team">Team</a><a href="https://outside.example/">Other</a></nav><main>Home</main></html>',
            "/team": '<html><title>Team</title><main><h1>Team</h1><a href="/people">People</a></main><footer>Skip me</footer></html>',
            "/people": '<html><main><a href="/">Back</a>People</main></html>',
        }
    )
    pages = source.discover()
    assert set(pages) == {"/index.md", "/team.md", "/people.md"} and not source.complete
    page, body = source.fetch_page(pages["/team.md"], 2000)
    assert page.title == "Team" and "# Team" in body and "Skip me" not in body
    assert seen.count(("/", False)) == 1


def test_aggregate_is_supplementary_and_scoped(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [Page](/guide/page.md)\n- [Outside](/other.md)",
            "/guide/llms-full.txt": f"""# Page
URL: {ROOT}/guide/page.md

Stale duplicate.
# Additional
- Canonical: {ROOT}/guide/extra

Extra content.
```
# Example
URL: {ROOT}/guide/fake
```
# Outside
URL: https://docs.example.org/page
# Unknown
No attribution.""",
            "/guide/page.md": "# Current\n\nFresh page.",
        },
        ROOT + "/guide",
    )
    pages = source.discover()
    assert set(pages) == {"/page.md.md", "/extra.md"}
    assert "Fresh page" in source.fetch_page(pages["/page.md.md"], 2000)[1]
    assert "Extra content" in source.fetch_page(pages["/extra.md"], 2000)[1]
    assert pages["/extra.md"].citation_url == ROOT + "/guide/extra"


def test_beyond_selective_budget_and_long_page(serve):
    source, _ = serve(
        {
            "/llms.txt": "\n".join(f"- [Page {n}](/page-{n}.md)" for n in range(150)),
            "/page-0.md": "# Releases\n\n" + "Detail. " * 12000,
        }
    )
    pages = source.discover()
    assert source.complete and len(pages) == 151
    assert len(source.fetch_page(pages["/page-0.md.md"], 200000)[1]) > 64000


@pytest.mark.parametrize(
    "body",
    ["", "  ", "\x00binary", '<form><input type="password"></form>', '<div><form><input type="password"></form></div>'],
)
def test_invalid_page_never_published(serve, body):
    source, _ = serve({"/llms.txt": "- [A](/a.md)", "/a.md": body})
    with pytest.raises(SyncFailed):
        source.fetch_page(source.discover()["/a.md.md"], 2000)


def test_limits_and_unsafe_redirect(serve, monkeypatch):
    monkeypatch.setattr(site, "_MAX_CANDIDATES", 2)
    source, _ = serve(
        {"/llms.txt": "- [A](/a.md)\n- [B](/b.md)\n- [C](/c.md)", "/a.md": (ROOT + "/login", b"Not A", "text/plain")}
    )
    pages = source.discover()
    assert not source.complete and len(pages) == 2
    with pytest.raises(public_fetch.PublicRedirectError):
        source.fetch_page(pages["/a.md.md"], 2000)


@pytest.mark.asyncio
@pytest.mark.parametrize("cls", [DocsKnowledge, WebsiteKnowledge])
async def test_shared_read_tool_and_site_paths(db, cls):
    knowledge = cls(db=db, url=ROOT)
    page = PageRead(
        path="/start.md.md",
        url=ROOT + "/start.md",
        title="Setup",
        revision="r1",
        text="one",
        offset=0,
        next_offset=3,
        total_chars=8,
        truncated=True,
    )
    knowledge.read_page = Mock(return_value=page)
    knowledge.aread_page = AsyncMock(return_value=page)
    sync = knowledge.read_tool(name="read_site")
    other = await knowledge.aread_tool(name="read_site")
    args = dict(path="/start.md", revision="r1", max_chars=3)
    result = sync.invoke(**args)
    assert result.structured_content == json.loads(result.content) == (await other.ainvoke(**args)).structured_content
    assert result.structured_content["path"] == "/start.md" and result.structured_content["next_offset"] == 3
    for read in (knowledge.read_page, knowledge.aread_page):
        read.assert_called_once_with("/start.md.md", revision="r1", offset=0, max_chars=3)
    knowledge.read_page.side_effect = PageChanged(current_revision="r2")
    assert json.loads(sync.invoke(**args).content)["current_revision"] == "r2"
    assert sync.invoke(path="../outside").is_error
    assert sync.functions["read_site"].annotations["readOnlyHint"]


def test_advertised_index_failure_is_incomplete_even_after_optional_probe(serve):
    source, _ = serve({"/llms.txt": "- [Index](/sitemap.md)\n- [One](/one.md)"})
    assert "/one.md.md" in source.discover()
    assert not source.complete and any("sitemap.md" in issue for issue in source.issues)


def test_markdown_fallback_requires_a_known_rendered_page(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [One](/one.md)\n- [Two](/two.md)",
            "/sitemap.xml": "<urlset><url><loc>/one/</loc></url></urlset>",
            "/one/": "<html><title>One</title><main>Rendered page</main></html>",
            "/two": "Wrong page",
        }
    )
    pages = source.discover()
    first, text = source.fetch_page(pages["/one.md"], 1000)
    assert first.citation_url == first.url == ROOT + "/one/" and text == "Rendered page"
    with pytest.raises(httpx.HTTPStatusError):
        source.fetch_page(pages["/two.md.md"], 1000)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "destination", ["/login", "/guide?token=secret", "https://other.example/guide", "http://127.0.0.1/guide"]
)
async def test_managed_transport_stops_before_untrusted_redirect(monkeypatch, destination):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": destination})

    monkeypatch.setattr(public_fetch, "_resolve", AsyncMock(return_value=[(0, 0, 0, "", ("93.184.216.34", 443))]))
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(public_fetch.PublicFetchError):
        await site._managed_fetch(ROOT + "/guide", WorkBudget(2), markdown=True)
    assert len(calls) == 1 and calls[0].headers["accept"].startswith("text/markdown")


def test_individual_markdown_page_uses_exact_url(serve):
    source, seen = serve({"/manual.md": "# Manual\n\nOnly one page."})
    source = WebsitePageSource(ROOT + "/manual.md", ROOT + "/manual.md", WorkBudget(5))
    pages = source.discover()
    page, body = source.fetch_page(pages["/manual.md.md"], 2000)
    assert page.citation_url == page.url == ROOT + "/manual.md"
    assert "Only one page" in body and seen == [("/manual.md", True)]


@pytest.mark.parametrize(
    "body", ["# " + "A" * 5000, "## Section\n\nDetails\n" * 2001], ids=["long-heading", "many-headings"]
)
def test_reject_unbounded_heading_expansion(serve, body):
    source, _ = serve({"/llms.txt": "- [One](/one.md)", "/one.md": body})
    with pytest.raises(ValueError, match="page_heading_limit"):
        source.fetch_page(source.discover()["/one.md.md"], 100_000)


def test_duplicate_markdown_exports_keep_rendered_citation(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [One](/one.md)\n- [One again](/one/index.md)",
            "/sitemap.xml": "<urlset><url><loc>/one/</loc></url></urlset>",
        }
    )
    pages = source.discover()
    assert set(pages) == {"/one.md", "/index.md"}
    assert pages["/one.md"].url == ROOT + "/one.md" and pages["/one.md"].citation_url == ROOT + "/one/"


@pytest.mark.parametrize(
    "index,content",
    [
        ("sitemap.md", "- [Setup](/guide/setup.md)"),
        ("sitemap.xml", "<urlset><url><loc>/guide/setup.md</loc></url></urlset>"),
    ],
)
def test_section_probes_its_own_indexes(serve, index, content):
    source, _ = serve(
        {
            "/guide/" + index: content,
            "/llms.txt": "- [Other](/unrelated.md)",
        },
        ROOT + "/guide",
    )
    assert set(source.discover()) == {"/setup.md.md"}
    assert source.complete


def test_section_landing_markdown_keeps_its_advertised_url(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [Guide](/guide.md)\n- [Setup](/guide/setup.md)",
            "/guide.md": "# Guide\n\nOverview.",
        },
        ROOT + "/guide",
    )
    pages = source.discover()
    assert source.complete and set(pages) == {"/index.md", "/setup.md.md"}
    page, body = source.fetch_page(pages["/index.md"], 1000)
    assert page.citation_url == ROOT + "/guide.md" and "Overview" in body


def test_missing_markdown_served_as_html_uses_advertised_rendered_page(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [Plans](/plans.md)",
            "/sitemap.xml": "<urlset><url><loc>/plans/</loc></url></urlset>",
            "/plans.md": "<html><main>Page not found</main></html>",
            "/plans/": "<html><main>Plans and prices</main></html>",
        }
    )
    page, body = source.fetch_page(source.discover()["/plans.md"], 1000)
    assert page.url == page.citation_url == ROOT + "/plans/"
    assert body == "Plans and prices"


def test_markdown_only_page_rejects_html_shell(serve):
    source, _ = serve(
        {
            "/llms.txt": "- [Plans](/plans.md)",
            "/plans.md": "<html><main>Page not found</main></html>",
        }
    )
    with pytest.raises(SyncFailed):
        source.fetch_page(source.discover()["/plans.md.md"], 1000)


def test_html_page_uses_heading_when_title_is_missing(serve):
    source, _ = serve(
        {
            "/": '<html><main><a href="/info">Info</a></main></html>',
            "/info": '<html><main><h1>About us</h1><a href="#team">Team</a><p>Our work.</p></main></html>',
        }
    )
    pages = source.discover()
    assert source.complete and len(pages) == 2
    page, _ = source.fetch_page(pages["/info.md"], 2000)
    assert page.title == "About us"


@pytest.mark.asyncio
async def test_refresh_retries_only_transient_fetch_failures(monkeypatch):
    url = ROOT + "/plans.md"
    request = httpx.Request("GET", url)

    def error(code):
        response = httpx.Response(code, request=request, headers={"Retry-After": "0"})
        return httpx.HTTPStatusError("unavailable", request=request, response=response)

    page = (url, b"# Plans\n\nAvailable.", "text/markdown")
    fetch = AsyncMock(side_effect=[error(429), error(503), page, error(404)])
    monkeypatch.setattr(public_fetch, "_fetch", fetch)
    assert await site._managed_fetch(url, WorkBudget(5)) == page
    with pytest.raises(httpx.HTTPStatusError):
        await site._managed_fetch(url, WorkBudget(5))
    assert fetch.await_count == 4
