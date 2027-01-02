"""Bounded site discovery and extraction for Knowledge.ingest and WebsiteKnowledge.

The discovery budget is independent of the (much smaller) indexing budget.
All built-in requests use the same DNS-pinned, same-origin transport, including
the indexes linked by robots.txt and llms.txt.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from copy import copy
from dataclasses import dataclass, field
from typing import List, Optional
from urllib.parse import urljoin, urlsplit

import httpx

from agno.knowledge.fetcher.base import _TEXT_CONTENT_TYPES, FetchedPage, PageFetcher
from agno.knowledge.ingestion import Candidate
from agno.knowledge.page._source import PageSource, is_non_page_file
from agno.knowledge.reader.llms_txt_reader import LLMsTxtReader
from agno.knowledge.reader.sitemap_reader import SitemapReader
from agno.knowledge.reader.utils.mdx import DocumentationMarkdown
from agno.knowledge.reader.utils.public_fetch import (
    PublicFetchError,
    PublicRedirectError,
    afetch_public_page,
    public_url,
)
from agno.knowledge.reader.utils.url_validation import is_host_allowed, validate_allowed_hosts
from agno.knowledge.reader.utils.urls import canonical_page_url, is_sitemap_url
from agno.utils.bounded import WorkBudget
from agno.utils.markdown import advance_code_fence

_MAX_CANDIDATES = 10_000
_MAX_INDEXES = 16
_MAX_BYTES = 2 * 1024 * 1024
_MAX_CHARS = 64_000
_PASSWORD_FIELD = 'form input[type="password" i]'
_MARKDOWN = DocumentationMarkdown(profile="fumadocs", strip_esm=False)


@dataclass
class Discovery:
    pages: List[Candidate] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    navigation_skipped: bool = False


def _validate(url: str, hosts: Optional[List[str]]) -> str:
    if len(url) > 2048 or "\\" in url or any(ord(c) < 33 for c in url):
        raise ValueError("Invalid page URL")
    parts = public_url(url)
    if parts.query or "@" in parts.netloc or not is_host_allowed(url, hosts):
        raise ValueError("Page URL must be on an allowed host without credentials or a query string")
    return parts._replace(fragment="").geturl()


def _rendered_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path.removesuffix("/index.md") if parts.path.endswith("/index.md") else parts.path.removesuffix(".md")
    return canonical_page_url(parts._replace(path=path).geturl())


def _candidate(url: str, title: str = "", section: str = "", description: str = "") -> Candidate:
    return Candidate(canonical_page_url(url), title[:256], section[:128], description[:512], url)


def _links(html: bytes) -> List[tuple[str, str]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    return [
        (str(a["href"]), a.get_text(" ", strip=True)[:256])
        for a in soup.find_all("a", href=True, limit=_MAX_CANDIDATES)
    ]


def _error(exc: Exception) -> str:
    # Provider and transport errors can include credentials or private redirect targets.
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, UnicodeDecodeError):
        return "Page text must be UTF-8"
    if isinstance(exc, PublicFetchError):
        return str(exc)
    if isinstance(exc, ValueError):
        return "Invalid URL or response"
    return type(exc).__name__


def _is_markdown_index(url: str) -> bool:
    return url.endswith(("/llms.txt", "/sitemap.md")) or "/_llms/" in urlsplit(url).path


async def _managed_fetch(
    url: str, budget: WorkBudget, *, markdown: bool = False, max_bytes: int = _MAX_BYTES
) -> tuple[str, bytes, str]:
    from agno.knowledge.reader.utils.public_fetch import _fetch as fetch

    async def download() -> tuple[str, bytes, str]:
        # A single throttled request should not turn a large refresh into a partial sync.
        attempt = 0
        while True:
            budget.remaining()
            try:
                return await fetch(url, min(_MAX_BYTES, max_bytes), managed=True, markdown=markdown)
            except (
                httpx.NetworkError,
                httpx.TimeoutException,
                httpx.RemoteProtocolError,
                httpx.HTTPStatusError,
            ) as exc:
                delay = PageSource._retry_delay(attempt, exc)
                if delay is None:
                    raise
                attempt += 1
                await asyncio.sleep(delay)

    final, body, mime = await asyncio.wait_for(download(), timeout=min(15, budget.remaining()))
    final = _validate(final, None)
    origin = urlsplit(url)
    destination = urlsplit(final)
    root_redirect = origin.path in ("", "/") and (origin.scheme, origin.netloc) == (
        destination.scheme,
        destination.netloc,
    )
    if not root_redirect and canonical_page_url(final) != canonical_page_url(url):
        raise PublicRedirectError("Website redirected to a different page")
    return final, body, mime.partition(";")[0].strip().lower()


async def _discover(
    url: str,
    allowed_hosts: Optional[List[str]] = None,
    *,
    single_page: bool = False,
    index_only: bool = False,
    budget: Optional[WorkBudget] = None,
) -> Discovery:
    """Managed refreshes also track parser issues and follow bounded HTML navigation."""
    managed = budget is not None
    hosts = validate_allowed_hosts(allowed_hosts)
    url = _validate(url, hosts)
    parts = urlsplit(url)
    if hosts is None:
        hosts = [parts.hostname or ""]
    if single_page:
        return Discovery([_candidate(url)], [url])

    root = f"{parts.scheme}://{parts.netloc}"
    report = Discovery()
    pages: dict[str, Candidate] = {}
    markdown_pages: dict[str, Candidate] = {}
    queue: deque[tuple[str, int]] = deque()
    scheduled: set[str] = set()
    navigation: set[str] = set()
    linked_indexes: set[str] = set()
    unavailable: set[str] = set()
    reader = LLMsTxtReader()
    explicit_index = is_sitemap_url(url) or _is_markdown_index(url)
    seed = _candidate(url)
    section_url = seed.url if not explicit_index and urlsplit(seed.url).path else None
    seed_urls = {seed.url, seed.url + ".md", seed.url + "/index.md"}
    limited = False

    def schedule(target: str, depth: int) -> None:
        nonlocal limited
        if target in scheduled:
            return
        if len(scheduled) >= (PageSource.max_indexes if managed else _MAX_INDEXES) or depth > PageSource.max_depth:
            limited = True
            return
        scheduled.add(target)
        queue.append((target, depth))

    def add(target: str, title: str = "", section: str = "", description: str = "", *, index: bool = False) -> None:
        nonlocal limited
        try:
            target = _validate(urljoin(current, target), hosts)
        except ValueError:
            return
        if parts.scheme == "https" and not target.startswith("https://"):
            # Older sitemaps and robots.txt can still advertise the same host over HTTP.
            if not managed or requested in navigation or _is_markdown_index(requested):
                return
            target = "https://" + parts.netloc + urlsplit(target).path
        if index_only and target.endswith("/llms-full.txt"):
            return
        if index or _is_markdown_index(target) or (managed and is_sitemap_url(target)):
            if managed:
                linked_indexes.add(target)
            schedule(target, depth + 1)
        elif not is_non_page_file(target) and not target.endswith("/llms-full.txt") and "/_snippets/" not in target:
            if len(pages) >= _MAX_CANDIDATES:
                limited = True
                return
            page = _candidate(target, title, section, description)
            markdown_index = _is_markdown_index(requested)
            # Fumadocs publishes the Markdown for /guide as /llms.mdx/guide.
            if markdown_index and "/llms.mdx/" in page.url:
                path = page.url.replace("/llms.mdx/", "/").removesuffix(".md")
                page = _candidate(path + ".md", title, section, description)
                if managed:
                    page.alternate_url = target
                else:
                    page.fallback_url = _rendered_url(page.url)
            # Filter before applying the discovery budget and the navigation fallback.
            if (
                section_url
                and page.url not in (section_url, section_url + ".md")
                and not page.url.startswith(section_url + "/")
            ):
                return
            if (markdown_index or managed) and page.markdown_url:
                # A plain .md link and a Fumadocs route can appear in separate indexes.
                known = markdown_pages.setdefault(page.url, page)
                if page.alternate_url:
                    known.alternate_url = page.alternate_url
            if (
                managed
                and requested in navigation
                and page.url not in pages
                and page.url != seed.url
                and not page.markdown_url
            ):
                navigation.add(target)
                schedule(target, depth + 1)
            pages.setdefault(page.url, page)

    if explicit_index:
        schedule(url, 0)
    else:
        if parts.path.strip("/"):
            schedule(url.rstrip("/") + "/llms.txt", 0)
            if managed and section_url:
                schedule(section_url + "/sitemap.md", 0)
                schedule(section_url + "/sitemap.xml", 0)
        if managed:
            schedule(root + "/sitemap.md", 0)
        for path in ("/llms.txt", "/robots.txt", "/sitemap.xml"):
            schedule(root + path, 0)

    def parse(raw: bytes) -> None:
        nonlocal limited
        if requested in navigation:
            links = _links(raw)
            if managed and len(links) >= _MAX_CANDIDATES:
                limited = True
            for href, title in links:
                add(href, title)
        elif requested.endswith("/robots.txt"):
            targets = SitemapReader._robots_sitemap_lines(raw.decode(errors="replace"))
            if managed and len(targets) > _MAX_INDEXES:
                limited = True
            for target in targets[:_MAX_INDEXES]:
                add(target, index=True)
            return
        elif _is_markdown_index(requested):
            # A leading section lets the reader handle flat lists as well as grouped indexes.
            _, entries, issues = reader._parse_index(
                "## Pages\n" + raw.decode(), current, line_offset=-1, optional_probe=optional
            )
            if managed and issues:
                report.warnings.append(f"{requested}: {issues[0]}")
            if not entries:
                if managed and optional:
                    # Some sites use llms.txt for prose. A later link still makes it required.
                    unavailable.add(requested)
                elif depth or explicit_index or managed:
                    report.warnings.append(f"No links found in {requested}")
                return
            for entry in entries:
                add(entry.url, entry.title, entry.section, entry.description)
                if len(pages) >= _MAX_CANDIDATES:
                    break
        else:
            # Reject compression and declarations before delegating to the XML parser.
            if b"\x00" in raw or b"<!DOCTYPE" in raw or raw.startswith(b"\x1f\x8b"):
                raise ValueError("Unsupported XML response")
            sitemap = SitemapReader._parse_sitemap(raw)
            if not sitemap:
                if depth or explicit_index or managed:
                    report.warnings.append(f"Invalid sitemap at {requested}")
                return
            is_index, locs = sitemap
            if managed and not locs:
                report.warnings.append(f"Empty sitemap at {requested}")
            for target in locs:
                add(target, index=is_index)
                if len(pages) >= _MAX_CANDIDATES or (is_index and limited):
                    break
        report.sources.append(requested)

    while True:
        if not queue and not explicit_index:
            if not pages or managed:
                schedule(root + "/sitemap_index.xml", 0)
            # Versioned sitemaps sometimes list only the landing page.
            if not queue and pages.keys() <= seed_urls:
                if index_only:
                    report.navigation_skipped = True
                    break
                navigation.add(url)
                schedule(url, 0)
        if not queue or len(pages) >= _MAX_CANDIDATES:
            break
        requested, depth = queue.popleft()
        optional = not explicit_index and depth == 0 and requested not in linked_indexes
        if managed and requested in navigation:
            optional = False
        try:
            if budget is None:
                current, raw = await afetch_public_page(requested, max_bytes=_MAX_BYTES, deadline=10)
            else:
                current, raw, mime = await _managed_fetch(requested, budget)
                if requested not in navigation and mime == "text/html":
                    unavailable.add(requested)
                    continue
            # Parse and validate a whole index off-loop. Only one worker touches the queue at a time.
            await asyncio.to_thread(parse, raw)
        except PublicRedirectError as exc:
            if managed and requested not in navigation:
                if exc.target and requested.endswith(".xml") and exc.target.endswith(".xml"):
                    # A redirected probe stays optional. A sitemap referenced by the site is required.
                    if not optional:
                        linked_indexes.add(exc.target)
                    schedule(exc.target, 0 if optional else depth + 1)
                    continue
                if optional:
                    unavailable.add(requested)
                    continue
            if managed and requested in navigation and requested != url:
                # Keep the original for publication checks. Only crawl validated permanent destinations.
                if exc.permanent and exc.target:
                    current = requested
                    add(exc.target)
                continue
            # The same redirect often applies to every index on the host.
            if str(exc) not in report.warnings:
                report.warnings.append(str(exc))
        except Exception as exc:
            # Some static hosts return 403 for a missing object. Never hide throttling or server errors.
            missing_codes = (403, 404, 410) if managed else (404,)
            if optional and isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in missing_codes:
                unavailable.add(requested)
            else:
                report.warnings.append(f"Could not read {requested} ({_error(exc)})")

    for missing in sorted(linked_indexes & unavailable):
        report.warnings.append(f"Could not read linked index {missing}")
    if queue or limited or len(pages) >= _MAX_CANDIDATES:
        report.warnings.append("Discovery limit reached")
    # A directory can have indexed children without a landing page of its own.
    if (
        not (index_only and not pages)
        and not explicit_index
        and (not section_url or not pages or (url in report.sources and seed_urls.isdisjoint(pages)))
    ):
        if len(pages) < _MAX_CANDIDATES:
            pages.setdefault(seed.url, seed)
    # Prefer the exact rendered URL from discovery over a Fumadocs default.
    # A standalone .md file keeps its own identity.
    for markdown, page in markdown_pages.items():
        rendered = _rendered_url(markdown)
        if rendered in pages:
            # The canonical ID drops trailing slashes and index.html. Fetch the advertised URL.
            paired = pages[rendered]
            if managed and paired.fallback_url:
                # Both /guide.md and /guide/index.md can describe the same rendered page.
                pages.pop(markdown, None)
                continue
            page.fallback_url = paired.fetch_url
            pages.pop(markdown, None)
            pages[rendered] = page
        if page.fallback_url or page.alternate_url:
            page.url = rendered
    report.pages = list(pages.values())
    if not pages:
        report.warnings.append("No eligible pages found")
    elif not managed and section_url and len(report.pages) == 1 and report.pages[0].url in seed_urls:
        report.warnings.append(
            f"Only this page was found. To discover the whole site, start at the site root ({root})."
        )
    return report


def _looks_like_html(text: str) -> bool:
    # Gateways may prepend a BOM or comments to a sign-in page served at a Markdown URL.
    start = re.sub(r"\A(?:[\s\ufeff]+|<!--.*?-->)+", "", text, flags=re.DOTALL)
    return re.match(r"<(?:!doctype|html|head|body|main|form|noscript)\b", start, re.IGNORECASE) is not None


def _markdown_has_sign_in_form(text: str) -> bool:
    # A login fragment can start with any tag. Ignore example forms inside fenced code.
    from bs4 import BeautifulSoup

    prose = []
    fence = None
    for line in text.splitlines():
        fence, delimiter = advance_code_fence(line, fence)
        if fence is None and not delimiter:
            prose.append(line)
    return BeautifulSoup("\n".join(prose), "html.parser").select_one(_PASSWORD_FIELD) is not None


def _html(page: Candidate, text: str) -> FetchedPage:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(text, "html.parser")
    title = (soup.title.get_text(strip=True) if soup.title else "") or page.title
    for element in soup(["script", "noscript", "style", "nav", "header", "footer", "aside", "head"]):
        element.decompose()
    main = soup.find("main") or soup.find("article") or soup.find(role="main") or soup.body or soup
    # Some sites return the sign-in form with HTTP 200 at the requested URL.
    if main.select_one(_PASSWORD_FIELD):
        return FetchedPage(page.url, error="Page requires sign-in")
    # Syntax highlighters split tokens across spans. Preserve whitespace inside code.
    for block in main.find_all("pre"):
        block.replace_with("```\n" + block.get_text().rstrip() + "\n```")
    for heading in main.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        heading.replace_with("#" * int(heading.name[1]) + " " + heading.get_text(" ", strip=True))
    return FetchedPage(page.url, main.get_text(separator="\n", strip=True), title[:256])


async def _fetch(page: Candidate, *, use_httpx: bool = False) -> FetchedPage:
    from agno.knowledge.reader.utils.public_fetch import _fetch as fetch

    async def download(url: str) -> tuple[str, bytes, str]:
        return await asyncio.wait_for(fetch(url, _MAX_BYTES), timeout=15)

    target = page.fetch_url or page.url
    try:
        try:
            final, raw, content_type = await download(target)
        except httpx.HTTPStatusError as exc:
            # A missing Markdown export can still have a working rendered page.
            # Only discovery establishes a fallback. Direct requests stay exact.
            if exc.response.status_code not in (404, 410) or not page.fallback_url or not page.alternate_url:
                raise
            target = page.fallback_url
            final, raw, content_type = await download(target)
            page.fetch_url = target
        final = _validate(final, None)
        if canonical_page_url(final) not in (canonical_page_url(target), page.url):
            return FetchedPage(page.url, error=f"Redirected to a different page. Use {final} directly.")
        mime = content_type.partition(";")[0].strip().lower()
        if mime == "application/json" or mime.endswith("+json"):
            return FetchedPage(page.url, error=f"not-html ({mime})")
        if use_httpx:
            # Preserve the fetcher's PDF and charset support on the bounded
            # transport. HTML still goes through the website sign-in checks.
            from agno.knowledge.fetcher.httpx import _is_html, _pdf_page_text

            if mime == "application/pdf" or raw.startswith(b"%PDF-"):
                return await asyncio.to_thread(_pdf_page_text, page.url, raw)
            response = httpx.Response(200, content=raw, headers={"content-type": content_type})
            text = raw.decode(response.encoding or "utf-8")
            if mime not in _TEXT_CONTENT_TYPES and not _is_html(mime, text):
                return FetchedPage(page.url, error=f"not-html ({mime or 'unknown content type'})")
        else:
            text = raw.decode()
        if "\x00" in text:
            return FetchedPage(page.url, error="binary content")
        if (page.markdown_url or mime in _TEXT_CONTENT_TYPES) and not _looks_like_html(text):
            if len(text) > _MAX_CHARS:
                return FetchedPage(page.url, error="page exceeds character limit")
            if "<form" in text.lower() and await asyncio.to_thread(_markdown_has_sign_in_form, text):
                return FetchedPage(page.url, error="Page requires sign-in")
            if not page.markdown_url:
                return FetchedPage(page.url, text, page.title)
            content = await asyncio.to_thread(_MARKDOWN, text, path=urlsplit(target).path)
            from agno.knowledge.chunking.page import clean_heading

            first_line = content.split("\n", 1)[0]
            title = clean_heading(first_line[2:], page_title=True) if first_line.startswith("# ") else page.title
            return FetchedPage(page.url, content, title[:256], "markdown")
        result = await asyncio.to_thread(_html, page, text)
        if result.content and len(result.content) > _MAX_CHARS:
            return FetchedPage(page.url, error="page exceeds character limit")
        return result
    except Exception as exc:
        return FetchedPage(page.url, error=_error(exc))


async def _extract(
    pages: List[Candidate], allowed_hosts: Optional[List[str]] = None, page_fetcher: Optional[PageFetcher] = None
) -> List[FetchedPage]:
    if not pages:
        return []
    hosts = validate_allowed_hosts(allowed_hosts)
    if hosts is None:
        hosts = [urlsplit(pages[0].url).hostname or ""]
    urls = [_validate(page.fetch_url or page.url, hosts) for page in pages]
    if page_fetcher is not None:
        from agno.knowledge.fetcher.httpx import HttpxPageFetcher
        from agno.knowledge.fetcher.parallel import ParallelPageFetcher

        # Keep the built-in HTTP path on the bounded website transport, even
        # when Parallel is unavailable. Explicit proxies and custom fetchers
        # own their transport. Never mutate a provider shared between runs.
        http = page_fetcher.fallback if type(page_fetcher) is ParallelPageFetcher else page_fetcher
        if type(http) is HttpxPageFetcher and http.proxy is None:
            candidates = dict(zip(urls, pages))
            semaphore = asyncio.Semaphore(http.concurrency)
            timeout = http.timeout

            async def read_url(url: str) -> FetchedPage:
                async with semaphore:
                    try:
                        result = await asyncio.wait_for(_fetch(candidates[url], use_httpx=True), timeout=timeout)
                    except asyncio.TimeoutError:
                        return FetchedPage(url, error="timeout")
                    # Match the exact submitted address before canonicalization.
                    result.url = url
                    return result

            async def fallback(batch: List[str]) -> List[FetchedPage]:
                return list(await asyncio.gather(*(read_url(url) for url in batch)))

            # HTTP has a deadline per page, and Parallel bounds each backend
            # call. A single deadline here would discard earlier successes.
            if type(page_fetcher) is ParallelPageFetcher:
                results = await page_fetcher._afetch_many(urls, hosts, fallback, timeout=60)
            else:
                results = await fallback(urls)
        else:
            results = []
            for start in range(0, len(urls), 10):
                batch = urls[start : start + 10]
                try:
                    request = page_fetcher.afetch_many(batch, allowed_hosts=hosts)
                    batch_pages = await asyncio.wait_for(request, timeout=60)
                    results.extend(p for p in batch_pages if p.url in batch)
                except Exception as exc:
                    results.extend(FetchedPage(url, error=_error(exc)) for url in batch)
        # Providers may reuse cached objects. Normalizing a citation and title
        # must not change the fetch URL on a subsequent refresh.
        by_url = {page.url: copy(page) for page in results}
        fetched = [by_url.get(url, FetchedPage(url, error="not fetched")) for url in urls]
    else:
        limit = asyncio.Semaphore(4)

        async def read(page: Candidate) -> FetchedPage:
            async with limit:
                return await _fetch(page)

        fetched = list(await asyncio.gather(*(read(page) for page in pages)))

    for item, candidate in zip(fetched, pages):
        item.url = candidate.url
        item.title = (item.title or candidate.title)[:256]
        if not item.error and not (item.content or "").strip():
            item.error = "empty page"
        if item.content and len(item.content) > _MAX_CHARS:
            item.error = "page exceeds character limit"
            item.content = None
    return fetched
