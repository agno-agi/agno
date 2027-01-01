"""No external requests. Exercise the same discovery and extraction used by both APIs."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

pytest.importorskip("bs4")

from agno.knowledge.reader import _website_ingest as site
from agno.knowledge.reader.page_fetcher import FetchedPage

ROOT = "https://product.example"
DOCS = "https://docs.product.example"
pytestmark = pytest.mark.asyncio


@pytest.fixture
def serve(monkeypatch):
    def install(routes):
        seen = []

        async def get(url, max_bytes):
            assert max_bytes <= 2 * 1024 * 1024
            seen.append(url)
            response = routes.get(url, 404)
            if isinstance(response, int):
                httpx.Response(response, request=httpx.Request("GET", url)).raise_for_status()
            return url, response.encode(), "text/html"

        monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch._fetch", get)
        return seen

    return install


async def test_nested_indexes_require_explicit_subdomain_and_preserve_markdown(serve):
    seen = serve(
        {
            ROOT + "/llms.txt": f"- [Docs]({DOCS}/llms.txt)\n- [Outside](https://other.example/llms.txt)",
            DOCS + "/llms.txt": "- [Guides](/_llms/guides.txt)",
            DOCS + "/_llms/guides.txt": """
## Getting started
- [First agent](/llms.mdx/start): Setup guide
- [Same page](/start#notes)
- [Index loop](/llms.txt)
- [Full dump](/llms-full.txt)
- [Spec](/openapi.json)
""",
            DOCS + "/start.md": "# Start\n\n<Note>Remember this</Note>\n\n```py\nprint(1)\n```",
        }
    )
    assert [p.url for p in (await site._discover(ROOT)).pages] == [ROOT]
    assert all(url.startswith(ROOT) for url in seen)
    hosts = ["PRODUCT.example", "docs.product.example"]
    discovery = await site._discover(ROOT, hosts)
    assert discovery.sources == [ROOT + "/llms.txt", DOCS + "/llms.txt", DOCS + "/_llms/guides.txt"]
    start, home = discovery.pages
    assert start == site.Candidate(
        DOCS + "/start",
        "First agent",
        "Getting started",
        "Setup guide",
        DOCS + "/start.md",
        fallback_url=DOCS + "/start",
    )
    assert home.url == ROOT
    assert DOCS + "/start.md" not in seen
    (page,) = await site._extract([start], hosts)
    assert page.url == DOCS + "/start" and page.extractor == "markdown"
    assert "```py\nprint(1)\n```" in page.content and "<Note>" not in page.content


async def test_robots_nested_sitemaps_keep_successful_shards_and_filter_untrusted_links(serve):
    seen = serve(
        {
            ROOT + "/robots.txt": f"Sitemap: {ROOT}/custom.xml\nSitemap: http://product.example/unsafe.xml",
            ROOT + "/custom.xml": """<sitemapindex>
<sitemap><loc>/a.xml</loc></sitemap><sitemap><loc>/b.xml</loc></sitemap>
<sitemap><loc>https://elsewhere.example/other.xml</loc></sitemap>
<sitemap><loc>/custom.xml</loc></sitemap></sitemapindex>""",
            ROOT + "/a.xml": """<urlset>
<url><loc>/guide/</loc></url><url><loc>/guide/index.html#anchor</loc></url>
<url><loc>https://product.example.evil.example/bait</loc></url>
<url><loc>http://127.0.0.1/</loc></url></urlset>""",
            ROOT + "/b.xml": 429,
        }
    )
    report = await site._discover(ROOT)
    assert [p.url for p in report.pages] == [ROOT + "/guide", ROOT]
    assert seen.count(ROOT + "/custom.xml") == 1
    assert all(url.startswith(ROOT + "/") for url in seen)
    assert any("429" in issue for issue in report.warnings)


async def test_malformed_index_falls_back_to_navigation_and_preserves_highlighted_code(serve):
    seen = serve(
        {
            ROOT + "/sitemap.xml": "<malformed",
            ROOT: """<html><head><title>Welcome</title></head><body>
<nav><a href="/guide">Guide</a><a href="/guide/">Guide again</a>
<a href="//other.example/">Off site</a><a href="/account?token=secret">Account</a></nav>
<main><h1>Example</h1><pre><span>if</span><span> good</span>:
    <span>print</span>(42)</pre></main></body></html>""",
        }
    )
    discovery = await site._discover(ROOT)
    assert [p.url for p in discovery.pages] == [ROOT + "/guide", ROOT]
    assert discovery.pages[0].title == "Guide"
    assert ROOT + "/guide" not in seen
    (page,) = await site._extract(discovery.pages[-1:])
    assert page.content == "# Example\n```\nif good:\n    print(42)\n```"
    assert page.title == "Welcome"


async def test_index_and_page_budgets(monkeypatch, serve):
    monkeypatch.setattr(site, "_MAX_INDEXES", 3)
    monkeypatch.setattr(site, "_MAX_CANDIDATES", 5)
    seen = serve(
        {
            ROOT + "/llms.txt": "\n".join(f"- [Shard](/_llms/{i}.txt)" for i in range(100)),
            ROOT + "/_llms/0.txt": "\n".join(f"- [Page](/{i}.md)" for i in range(100)),
        }
    )
    discovery = await site._discover(ROOT + "/llms.txt")
    assert len(seen) <= 3 and len(discovery.pages) == 5 and discovery.warnings
    assert all("_llms" in url or url.endswith("/llms.txt") for url in seen)


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1", "file:///path", ROOT + ":8080", "https://a@product.example", ROOT + "?token=secret", DOCS],
)
async def test_bad_seed_rejected_before_any_fetch(serve, url):
    seen = serve({})
    with pytest.raises(ValueError):
        await site._discover(url, ["product.example"])
    assert not seen


async def test_untrusted_fetch_results_and_oversized_pages_do_not_replace_content(serve):
    seen = serve({ROOT + "/guide.md": "x" * 64001})
    report = await site._discover(ROOT + "/guide.md", single_page=True)
    assert not seen
    (page,) = await site._extract(report.pages)
    assert not page.ok and "limit" in page.error and seen == [ROOT + "/guide.md"]
    custom = AsyncMock()
    custom.afetch_many.return_value = [FetchedPage(DOCS, "Unrequested page")]
    (page,) = await site._extract(report.pages, page_fetcher=custom)
    assert not page.ok and page.url == ROOT + "/guide.md"
    custom.afetch_many.assert_awaited_once_with([ROOT + "/guide.md"], allowed_hosts=["product.example"])


async def test_cancellation_stops_queued_extraction(monkeypatch):
    started = asyncio.Event()
    active = 0
    total = 0

    async def get(url, max_bytes):
        nonlocal active, total
        active += 1
        total += 1
        if active == 4:
            started.set()
        try:
            await asyncio.Event().wait()
        finally:
            active -= 1

    monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch._fetch", get)
    task = asyncio.create_task(site._extract([site.Candidate(f"{ROOT}/{i}") for i in range(10)]))
    await asyncio.wait_for(started.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert active == 0 and total == 4


@pytest.mark.parametrize("suffix", ["/", "/index.html"])
async def test_fetch_exact_page_before_canonicalization(serve, suffix):
    url = ROOT + "/docs" + suffix
    seen = serve({url: "<main>Exact page</main>"})
    discovery = await site._discover(url, single_page=True)
    (page,) = await site._extract(discovery.pages)
    assert seen == [url]
    assert page.content == "Exact page" and page.url == ROOT + "/docs"


async def test_noscript_is_excluded_without_losing_html_content(serve):
    url = ROOT + "/guide"
    serve({url: "<main><noscript>Enable JavaScript</noscript><p>Guide text</p></main>"})
    assert (await site._fetch(site.Candidate(url))).content == "Guide text"


async def test_markdown_with_comments_and_example_form_stays_markdown(serve):
    url = ROOT + "/guide.md"
    serve({url: '<!-- generated -->\n# Guide\n\n```html\n<form><input type="password"></form>\n```'})
    page = await site._fetch(site.Candidate(url, fetch_url=url))
    assert page.ok and page.extractor == "markdown" and "```html" in page.content


async def test_same_page_redirect_keeps_the_source(monkeypatch):
    url = ROOT + "/guide"
    monkeypatch.setattr(
        "agno.knowledge.reader.utils.public_fetch._fetch",
        AsyncMock(return_value=(url + "/", b"<main>Welcome</main>", "text/html")),
    )
    page = await site._fetch(site.Candidate(url))
    assert page.ok and page.url == url


async def test_section_falls_back_to_navigation_when_indexes_only_have_siblings(serve):
    serve(
        {
            ROOT + "/llms.txt": "- [Other](/elsewhere.md)",
            ROOT + "/docs": '<a href="/docs/guide">Guide</a><a href="/docs-old">Old</a>',
        }
    )
    result = await site._discover(ROOT + "/docs")
    assert {page.url for page in result.pages} == {ROOT + "/docs", ROOT + "/docs/guide"}


async def test_transport_errors_are_actionable_without_exposing_private_values(monkeypatch):
    from agno.knowledge.reader.utils import public_fetch

    target = ROOT + "/guide"
    monkeypatch.setattr(public_fetch, "_resolve", AsyncMock(return_value=[(None, None, None, None, ("1.1.1.1", 443))]))
    redirect = httpx.Response(301, headers={"Location": "https://www.product.example/guide?token=private"})
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: redirect))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)
    page = await site._fetch(site.Candidate(target))
    assert "final public URL" in page.error and "www.product.example" in page.error
    assert "private" not in page.error and "/guide" not in page.error
    assert "Agno" in redirect.request.headers["user-agent"]
    monkeypatch.setattr(
        "agno.knowledge.reader.utils.public_fetch._fetch", AsyncMock(return_value=(target, b"caf\xe9", "text/html"))
    )
    assert "UTF-8" in (await site._fetch(site.Candidate(target))).error
    assert "private" not in site._error(ValueError("private"))


async def test_indexed_section_does_not_invent_a_landing_page(serve):
    serve({ROOT + "/llms.txt": "- [Overview](/teams/overview.md)\n- [Other](/other.md)"})
    result = await site._discover(ROOT + "/teams")
    assert [page.url for page in result.pages] == [ROOT + "/teams/overview.md"]
    assert not result.warnings


async def test_repeated_redirects_produce_one_discovery_warning(monkeypatch):
    from agno.knowledge.reader.utils import public_fetch

    monkeypatch.setattr(public_fetch, "_resolve", AsyncMock(return_value=[(None, None, None, None, ("1.1.1.1", 443))]))
    factory = httpx.AsyncClient

    def redirect(request):
        assert request.headers["host"] == "product.example"
        return httpx.Response(301, headers={"Location": "https://www.product.example" + request.url.path})

    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: factory(transport=httpx.MockTransport(redirect), **kwargs)
    )
    discovery = await site._discover(ROOT)
    assert len(discovery.warnings) == 1
    assert "www.product.example" in discovery.warnings[0]


async def test_sparse_index_reads_links_only_within_the_seed_section(serve):
    seed = ROOT + "/en/latest/"
    seen = serve(
        {
            ROOT
            + "/sitemap.xml": "<urlset><url><loc>/en/latest/</loc></url><url><loc>/en/stable/</loc></url></urlset>",
            seed: '<a href="user/install/">Install</a><a href="user/quickstart/">Start</a><a href="/other">Other</a>',
        }
    )
    result = await site._discover(seed)
    assert {page.url for page in result.pages} == {seed.rstrip("/"), seed + "user/install", seed + "user/quickstart"}
    assert seen.count(seed) == 1 and not result.warnings
