"""Website discovery and agent tools without network, storage or provider calls."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

pytest.importorskip("bs4")

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.knowledge.page import PageChanged, PageMoved, PageRead, SyncFailed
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


@pytest.mark.parametrize("index_only", [True, False])
def test_section_index_skips_relative_snippets(serve, index_only):
    source, seen = serve(
        {
            "/llms.txt": "- [SDK](_llms/sdk.md)",
            "/_llms/sdk.md": "- [Setup](/setup.md)\n- [Example](_snippets/example.md)\n- [Export](llms-full.txt)",
            "/_llms/_snippets/example.md": "# Example",
        }
    )
    source.index_only = index_only
    pages = source.discover()
    assert ("/_llms/sdk.md", False) in seen
    assert not any("/_snippets/" in path or path == "/_llms/llms-full.txt" for path, _ in seen)
    assert source.complete and any(page.url == ROOT + "/setup.md" for page in pages.values())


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
    page = source.discover()["/a.md.md"]
    with pytest.raises(PageMoved if "<form" in body else SyncFailed):
        source.fetch_page(page, 2000)
    source.published[page.path] = page
    with pytest.raises(SyncFailed):
        source.fetch_page(page, 2000)


def test_limits_and_unsafe_redirect(serve, monkeypatch):
    monkeypatch.setattr(site, "_MAX_CANDIDATES", 2)
    source, _ = serve(
        {"/llms.txt": "- [A](/a.md)\n- [B](/b.md)\n- [C](/c.md)", "/a.md": (ROOT + "/login", b"Not A", "text/plain")}
    )
    pages = source.discover()
    assert not source.complete and len(pages) == 2
    with pytest.raises(PageMoved):
        source.fetch_page(pages["/a.md.md"], 2000)
    source.published = pages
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


@pytest.mark.parametrize("landing", ["/guide", "/guide/"])
def test_section_landing_keeps_exact_fallback_and_verifies_before_pruning(serve, landing):
    routes = {
        "/llms.txt": "- [Landing](/guide.md)\n- [Setup](/guide/setup.md)",
        "/sitemap.xml": f"<urlset><url><loc>{landing}</loc></url></urlset>",
        "/guide.md": "# Guide\n\nFirst version.",
        landing: "<html><main>New landing page.</main></html>",
    }
    source, _ = serve(routes, ROOT + "/guide")
    published = source.discover()
    assert published["/index.md"].citation_url == ROOT + landing
    del routes["/sitemap.xml"], routes["/guide.md"]
    source, _ = serve(routes, ROOT + "/guide")
    source.published = published
    page, text = source.fetch_page(source.discover()["/index.md"], 1000)
    assert page.url == page.citation_url == ROOT + landing and text == "New landing page."

    routes["/llms.txt"] = "- [Setup](/guide/setup.md)"
    source, seen = serve(routes, ROOT + "/guide")
    source.published = published
    assert "/index.md" not in source.discover()
    assert source.complete and (landing, False) in seen
    assert source.retained_paths == {"/index.md"}


@pytest.mark.parametrize("available", ["/llms.mdx/teams/overview", "/teams/overview.md", "/teams/overview"])
def test_fumadocs_tries_published_endpoint_before_derived_routes(serve, available):
    source, seen = serve(
        {
            "/llms.txt": "- [Teams](/llms.mdx/teams/overview)",
            available: "# Teams\n\nUse teams.",
        }
    )
    page, text = source.fetch_page(source.discover()["/teams/overview.md"], 1000)
    assert [url for url, markdown in seen if markdown][0] == "/llms.mdx/teams/overview"
    assert page.url == page.citation_url == ROOT + available and "Use teams." in text


def test_http_sitemap_entries_are_requested_over_https_on_the_same_host_only(serve):
    source, seen = serve(
        {
            "/robots.txt": "Sitemap: http://example.org/site.xml\nSitemap: http://other.example/site.xml",
            "/site.xml": "<urlset><url><loc>http://example.org/page</loc></url>"
            "<url><loc>http://other.example/outside</loc></url>"
            "<url><loc>http://example.org/private?secret=1</loc></url></urlset>",
            "/page": "Good page",
        }
    )
    pages = source.discover()
    assert source.complete and set(pages) == {"/page.md", "/index.md"}
    assert ("/site.xml", False) in seen
    assert source.fetch_page(pages["/page.md"], 1000)[0].url == ROOT + "/page"


def test_fenced_comments_are_not_chunk_headings(serve):
    body = "# Guide\n\n~~~ini\n" + "# comment\n" * 2001 + "~~~"
    source, _ = serve({"/llms.txt": "- [Guide](/guide.md)", "/guide.md": body})
    assert source.fetch_page(source.discover()["/guide.md.md"], 100000)[1] == body


@pytest.mark.parametrize(
    "name,raw,accepted",
    [
        ("/guide.md", b"# Guide\n\nDetails", True),
        ("/guide.md", b"\x00not text", False),
        ("/guide.md", b"<html><main>Not found</main></html>", False),
        ("/guide", b"unknown binary", False),
    ],
)
def test_generic_content_type_only_for_textual_markdown(serve, name, raw, accepted):
    source, _ = serve(
        {
            "/llms.txt": f"- [Guide]({name})",
            name: (ROOT + name, raw, "application/octet-stream"),
        }
    )
    page = source.discover()[name + ".md"]
    if accepted:
        assert source.fetch_page(page, 1000)[1] == raw.decode()
    else:
        with pytest.raises(SyncFailed if name.endswith(".md") else PageMoved):
            source.fetch_page(page, 1000)


@pytest.fixture
def transport(monkeypatch):
    """Exercise the production redirect, content type and size checks without network access."""
    routes = {"/": (200, "text/html", "<main>Home</main>")}
    seen = []

    def handler(request):
        path = request.url.path
        seen.append(path)
        status, kind, body = routes.get(path, (404, "text/plain", ""))
        headers = {"location" if 300 <= status < 400 else "content-type": kind, "content-length": str(len(body))}
        return httpx.Response(status, headers=headers, stream=httpx.ByteStream(body.encode()))

    monkeypatch.setattr(public_fetch, "_resolve", AsyncMock(return_value=[(0, 0, 0, "", ("93.184.216.34", 443))]))
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    return routes, seen


@pytest.mark.parametrize(
    "status,target,replaced",
    [
        (301, "/plans", True),
        (308, "/plans", True),
        (302, "/plans", False),
        (301, "/login", False),
        (301, "/", False),
        (301, "https://external.example/plans", False),
    ],
)
def test_omitted_page_must_permanently_redirect_to_a_known_replacement(transport, status, target, replaced):
    routes, seen = transport
    routes["/llms.txt"] = (200, "text/plain", "- [Pricing](/pricing)")
    previous = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5)).discover()
    routes["/llms.txt"] = (200, "text/plain", "- [Plans](/plans)")
    routes["/pricing"] = (status, target, "")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    source.published = previous
    assert "/plans.md" in source.discover()
    assert source.complete and "/pricing" in seen
    assert source.retained_paths == (set() if replaced else {"/pricing.md"})
    assert source.replacement_paths == ({"/plans.md"} if replaced else set())
    assert "/plans" not in seen and "/login" not in seen


def test_redirected_sitemap_and_optional_probes(transport):
    routes, seen = transport
    routes.update(
        {
            "/sitemap.xml": (301, "/sitemap_index.xml", ""),
            "/sitemap_index.xml": (200, "application/xml", "<urlset><url><loc>/plans</loc></url></urlset>"),
            "/sitemap.md": (302, "/home", ""),
            "/llms-full.txt": (301, "/export", ""),
            "/plans": (200, "text/html ; charset=utf-8", "<main>Plans</main>"),
        }
    )
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    pages = source.discover()
    assert source.complete and seen.count("/sitemap_index.xml") == 1
    assert source.fetch_page(pages["/plans.md"], 1000)[1] == "Plans"
    assert "/home" not in seen and "/export" not in seen


def test_root_can_redirect_within_the_site(transport):
    routes, seen = transport
    routes["/"] = (302, "/en/", "")
    routes["/en/"] = (200, "text/html", '<main>Welcome<a href="plans">Plans</a></main>')
    routes["/en/plans"] = (200, "text/html", "<main>Pricing</main>")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    pages = source.discover()
    assert source.complete and "/en/plans.md" in pages
    assert "Welcome" in source.fetch_page(pages["/index.md"], 1000)[1]
    routes["/"] = (301, "https://other.example/other", "")
    with pytest.raises(public_fetch.PublicRedirectError):
        source.fetch_page(pages["/index.md"], 1000)
    assert "/other" not in seen


def test_oversized_optional_export_does_not_block_refresh(transport):
    routes, _ = transport
    routes["/llms-full.txt"] = (200, "text/plain", "x" * (site._MAX_BYTES + 1))
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    assert "/index.md" in source.discover() and source.complete


def test_fumadocs_keeps_rendered_fallback_after_using_md_export(serve):
    routes = {
        "/llms.txt": "- [Teams](/llms.mdx/teams/overview)",
        "/teams/overview.md": "# Teams\n\nMarkdown",
    }
    source, _ = serve(routes)
    page, _ = source.fetch_page(source.discover()["/teams/overview.md"], 1000)
    del routes["/teams/overview.md"]
    routes["/teams/overview"] = "<html><main>Rendered</main></html>"
    source, _ = serve(routes)
    source.published = {page.path: page}
    updated, body = source.fetch_page(source.discover()[page.path], 1000)
    assert updated.citation_url == ROOT + "/teams/overview" and body == "Rendered"


def test_redirected_root_does_not_duplicate_an_indexed_locale(transport):
    routes, _ = transport
    routes["/"] = (301, "/en/", "")
    routes["/en/"] = (200, "text/html", "<main>Welcome</main>")
    routes["/sitemap.xml"] = (301, "/wp-sitemap.xml", "")
    routes["/wp-sitemap.xml"] = (200, "application/xml", "<urlset><url><loc>/en/</loc></url></urlset>")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    pages = source.discover()
    assert source.complete
    assert source.fetch_page(pages["/en.md"], 1000)[1] == "Welcome"
    with pytest.raises(PageMoved):
        source.fetch_page(pages["/index.md"], 1000)


def test_redirected_missing_sitemap_is_optional_only_when_not_advertised(transport):
    routes, _ = transport
    routes["/sitemap.xml"] = (301, "/sitemap_index.xml", "")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    assert source.discover() and source.complete
    routes["/robots.txt"] = (200, "text/plain", "Sitemap: /sitemap.xml")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    assert source.discover() and not source.complete


@pytest.mark.parametrize("probe", [403, "# About\n\nOur product.", "1. [Guide](/guide)"])
def test_optional_probe_without_usable_links_does_not_block_sitemap(serve, probe):
    routes = {
        "/llms.txt": probe,
        "/sitemap.md": 403,
        "/robots.txt": 403,
        "/sitemap_index.xml": 403,
        "/sitemap.xml": "<urlset><url><loc>/guide</loc></url></urlset>",
    }
    source, _ = serve(routes)
    assert "/guide.md" in source.discover() and source.complete
    routes["/robots.txt"] = "Sitemap: /llms.txt"
    source, _ = serve(routes)
    assert "/guide.md" in source.discover() and not source.complete


@pytest.mark.parametrize("probe", [429, 503, "- [Guide](/guide)\n1. [Other](/other)"])
def test_throttled_failed_or_partially_parsed_index_stays_incomplete(serve, monkeypatch, probe):
    monkeypatch.setattr(site.PageSource, "fetch_attempts", 1)
    source, _ = serve({"/llms.txt": probe, "/sitemap.xml": "<urlset><url><loc>/guide</loc></url></urlset>"})
    assert source.discover() and not source.complete


def test_optional_export_timeout(serve, monkeypatch):
    source, _ = serve({"/llms.txt": "- [Guide](/guide)"})
    monkeypatch.setattr(source, "_download", Mock(side_effect=asyncio.TimeoutError))
    assert "/guide.md" in source.discover() and source.complete


@pytest.mark.parametrize("first", ["/llms.mdx/teams/overview", "/teams/overview.md"])
def test_overlapping_indexes_preserve_fumadocs_endpoint(serve, first):
    advertised = "/llms.mdx/teams/overview"
    derived = "/teams/overview.md"
    second = derived if first == advertised else advertised
    source, seen = serve(
        {
            "/sitemap.md": f"- [Team]({first})",
            "/llms.txt": f"- [Team]({second})",
            advertised: "# Teams\n\nAvailable.",
        }
    )
    pages = source.discover()
    assert source.complete and set(pages) == {derived, "/index.md"}
    page, _ = source.fetch_page(pages[derived], 2000)
    assert page.url == page.citation_url == ROOT + advertised and (derived, True) not in seen


@pytest.mark.parametrize("status,target", [(301, "/guide/"), (308, "/guide/"), (302, "/guide/"), (301, "/login")])
def test_only_permanent_redirects_to_known_fallbacks_are_accepted(transport, status, target):
    routes, seen = transport
    routes["/llms.txt"] = (200, "text/plain", "- [Guide](/guide.md)")
    routes["/sitemap.xml"] = (200, "application/xml", "<urlset><url><loc>/guide/</loc></url></urlset>")
    routes["/guide.md"] = (status, target, "")
    routes["/guide/"] = (200, "text/html", "<main>The guide</main>")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    page = source.discover()["/guide.md"]
    if status == 302 or target == "/login":
        with pytest.raises(PageMoved):
            source.fetch_page(page, 2000)
        source.published[page.path] = page
        with pytest.raises(public_fetch.PublicRedirectError):
            source.fetch_page(page, 2000)
        assert target not in seen
    else:
        updated, body = source.fetch_page(page, 2000)
        assert updated.url == updated.citation_url == ROOT + target and body == "The guide"


def test_fumadocs_redirect_to_derived_markdown(transport):
    routes, _ = transport
    routes["/llms.txt"] = (200, "text/plain", "- [Team](/llms.mdx/team)")
    routes["/llms.mdx/team"] = (301, "/team.md", "")
    routes["/team.md"] = (200, "text/markdown", "# Teams\n\nAvailable.")
    source = WebsitePageSource(ROOT + "/", ROOT, WorkBudget(5))
    page, _ = source.fetch_page(source.discover()["/team.md"], 2000)
    assert page.url == page.citation_url == ROOT + "/team.md"


@pytest.mark.parametrize("status", [429, 503])
def test_new_page_server_failures_are_not_skipped(serve, monkeypatch, status):
    monkeypatch.setattr(site.PageSource, "fetch_attempts", 1)
    source, _ = serve({"/llms.txt": "- [Guide](/guide)", "/guide": status})
    with pytest.raises(httpx.HTTPStatusError):
        source.fetch_page(source.discover()["/guide.md"], 2000)
