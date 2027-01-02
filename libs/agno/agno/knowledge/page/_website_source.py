"""Website discovery for the managed page coordinator."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from dataclasses import replace
from urllib.parse import urlsplit

import httpx

from agno.agents.base import run_coroutine_sync
from agno.fs.errors import InvalidPathError
from agno.knowledge.chunking.page import clean_heading
from agno.knowledge.ingestion import Candidate
from agno.knowledge.page._source import PageSource, SourcePage, is_non_page_file
from agno.knowledge.page.search import to_page_path, to_site_path
from agno.knowledge.page.types import PageMoved, SyncFailed
from agno.knowledge.reader import _website_ingest as site
from agno.knowledge.reader.utils.urls import canonical_page_url
from agno.utils.markdown import advance_code_fence

_ATTRIBUTION = re.compile(r"^(?:- )?(?:URL|Canonical|Source):\s+(https://\S+)$", re.I)


def _export_pages(text: str) -> Iterator[tuple[str, str, str]]:
    """Accept only explicitly attributed pages. Ignore headings in code examples."""
    fence = None
    block: list[str] = []
    urls: list[str] = []
    for line in [*text.splitlines(), "# "]:
        fence, delimiter = advance_code_fence(line, fence)
        if fence is None and not delimiter and line.startswith("# "):
            if block and len(urls) == 1:
                yield urls[0], block[0][2:].strip(), "\n".join(block).strip()
            block = [line]
            urls = []
        elif block:
            if fence is None and not delimiter and len(block) < 12:
                match = _ATTRIBUTION.fullmatch(line)
                if match:
                    urls.append(match[1])
            block.append(line)


class WebsitePageSource(PageSource):
    """Discover one origin, then download pages on the coordinator's bounded workers."""

    use_published_pages = True

    def _path(self, url: str) -> str:
        base = urlsplit(self.base).path
        path = urlsplit(canonical_page_url(url)).path
        if base and path == base + ".md":
            return "/index.md"
        if path != base and not path.startswith(base + "/"):
            raise ValueError("Page outside website scope")
        relative = path[len(base) :] or "/"
        key = to_page_path(relative)
        if to_site_path(key) == "/" and relative != "/":
            raise ValueError("Ambiguous index path")
        return key

    def _citation(self, url: str) -> str:
        # A Fumadocs export can live outside the configured section.
        if url == self.base or url.startswith(self.base + "/") or url == self.base + ".md":
            return self.public + url[len(self.base) :]
        return url

    def _targets(self, page: SourcePage) -> tuple[str, ...]:
        """Try advertised Markdown, its .md export, then the exact rendered URL."""
        if page.rendered_url:
            return (*page.markdown_urls, page.rendered_url)
        if not page.markdown_urls:
            return (page.url,)
        # Keep the conventional HTML fallback if only the derived .md link remains.
        previous = self.published.get(page.path)
        if len(page.markdown_urls) > 1 or (previous and len(previous.markdown_urls) > 1):
            return (*page.markdown_urls, site._rendered_url(page.markdown_urls[-1]))
        return page.markdown_urls

    def discover(self) -> dict[str, SourcePage]:
        single_page = self.url.endswith(".md") and not site._is_markdown_index(self.url)
        if single_page and self.public == self.url:
            self.public = self.base
        report = run_coroutine_sync(
            site._discover(self.url, budget=self.budget, single_page=single_page, index_only=self.index_only)
        )
        if report.navigation_skipped:
            self._incomplete("HTML navigation skipped during index discovery", "navigation_required")
        for issue in report.warnings:
            self._incomplete(issue, "website_discovery_issue")
        pages: dict[str, SourcePage] = {}
        self.exports: dict[str, str] = {}
        # An HTML-only site can later start advertising Markdown instead.
        self._historical_citations: set[str] = set()
        by_rendered = {
            canonical_page_url(page.rendered_url): page for page in self.published.values() if page.rendered_url
        }
        paired = {
            url: page
            for page in self.published.values()
            if page.rendered_url or len(page.markdown_urls) > 1
            for url in page.markdown_urls
        }
        for candidate in report.pages:
            try:
                path = self._path(candidate.url)
                source = self._target(candidate.fetch_url or candidate.url)
                markdown = tuple(self._target(url) for url in (candidate.alternate_url, candidate.markdown_url) if url)
                rendered = self._target(candidate.fallback_url) if candidate.fallback_url else None
                if not markdown:
                    rendered = source
                elif not rendered:
                    previous = paired.get(source) or by_rendered.get(site._rendered_url(source))
                    if previous:
                        path, rendered = previous.path, previous.rendered_url
                        if rendered:
                            self._historical_citations.add(rendered)
                primary = markdown[0] if markdown else source
                if path in pages:
                    raise ValueError("Ambiguous page path")
                pages[path] = SourcePage(
                    path,
                    primary,
                    candidate.title,
                    self._citation(rendered or primary),
                    candidate.section,
                    candidate.description,
                    markdown_urls=markdown,
                    rendered_url=rendered,
                )
            except (ValueError, InvalidPathError):
                self._incomplete("Invalid or ambiguous website page path")
        if not single_page and (self.index_only or not self._supplement(pages)):
            # The optional export could not establish which of its own pages disappeared.
            self.retained_paths = {
                path
                for path, previous in self.published.items()
                if previous.url == self.base + "/llms-full.txt" and path not in pages
            }
            if self.index_only and self.retained_paths:
                self._incomplete("Some published pages came from the skipped website export", "export_skipped")
        if not pages:
            raise SyncFailed()
        self._destinations = {
            canonical_page_url(url): page.path
            for page in pages.values()
            if page.path not in self.exports
            for url in (*page.markdown_urls, page.rendered_url)
            if url and url not in self._historical_citations
        }
        # The root is probed by default. A catch-all redirect there is not evidence of a move.
        self._destinations.pop(canonical_page_url(self.base), None)
        if self.complete and self.verify_removals:
            self._verify_removals(pages)
        return pages

    def _download(
        self, url: str, *, markdown: bool = False, max_bytes: int = site._MAX_BYTES
    ) -> tuple[str, bytes, str]:
        return run_coroutine_sync(
            site._managed_fetch(self._target(url), self.budget, markdown=markdown, max_bytes=max_bytes)
        )

    def _supplement(self, pages: dict[str, SourcePage]) -> bool:
        """Fill gaps from the optional export. Only a parsed export can confirm omissions."""
        url = self.base + "/llms-full.txt"
        try:
            _, raw, mime = self._download(url)
            content = raw.decode()
        except (httpx.HTTPError, site.PublicFetchError, UnicodeDecodeError, asyncio.TimeoutError, TimeoutError):
            return False
        if mime in ("text/html", "application/xhtml+xml") or site._looks_like_html(content):
            return False
        parsed = False
        represented = {
            site._rendered_url(page.markdown_urls[-1] if page.markdown_urls else page.url) for page in pages.values()
        }
        for target, title, text in _export_pages(content):
            if not target.startswith(self.base + "/") or is_non_page_file(target):
                continue
            try:
                target = self._target(target)
                relative = target[len(self.base) :]
                path = self._path(target)
            except (ValueError, InvalidPathError):
                self._incomplete("Invalid page in website export")
                continue
            parsed = True
            if path in pages or site._rendered_url(target) in represented:
                continue
            if len(pages) >= site._MAX_CANDIDATES:
                self._incomplete("Website page limit reached")
                break
            if path in self.published and self.published[path].url != url:
                # Never replace an individual publication with a partial aggregate.
                self._incomplete(f"Only the aggregate export still lists {path}")
                continue
            if "<form" in text.lower() and site._markdown_has_sign_in_form(text):
                self._incomplete("Sign-in form in website export")
                continue
            represented.add(site._rendered_url(target))
            self.exports[path] = text
            pages[path] = SourcePage(path, url, title[:256], self.public + relative, section="", rendered_url=target)
        return parsed

    def fetch_page(self, page: SourcePage, max_bytes: int) -> tuple[SourcePage, str]:
        if page.path in self.exports:
            text = self.exports[page.path]
        else:
            page, text = self._fetch_individual(page, max_bytes)
            # Keep retired Markdown URLs for removal checks, never ahead of a current listing.
            previous = self.published.get(page.path)
            if previous and len(previous.markdown_urls) > len(page.markdown_urls):
                page = replace(page, markdown_urls=previous.markdown_urls)
        # Bound heading repetition before the chunker builds breadcrumbs for every section.
        headings = 0
        fence = None
        for line in text.splitlines():
            fence, delimiter = advance_code_fence(line, fence)
            if fence is None and not delimiter and line.startswith(("# ", "## ", "#\t", "##\t")):
                headings += 1
                if headings > 2000 or len(line) > 2000:
                    raise ValueError("page_heading_limit")
        return page, text

    def _fetch_individual(self, page: SourcePage, max_bytes: int) -> tuple[SourcePage, str]:
        targets = self._targets(page)
        # Skipping a published page would let the coordinator delete its last good copy.
        optional = page.path not in self.published and page.path != "/index.md" and page.url != self.url
        moved_to = None
        # A forbidden export or an HTML response allows fallback without proving removal.
        markdown_unconfirmed = False
        for index, target in enumerate(targets):
            expect_markdown = target in page.markdown_urls
            try:
                final, raw, mime = self._download(target, markdown=expect_markdown or index == 0, max_bytes=max_bytes)
            except site.PublicRedirectError as exc:
                if exc.permanent and exc.target:
                    destination = canonical_page_url(exc.target)
                    if any(canonical_page_url(url) == destination for url in targets[index + 1 :]):
                        continue
                    if self._destinations.get(destination) not in (None, page.path):
                        # A Markdown export can move while the rendered page remains live.
                        moved_to = destination
                        continue
                if optional:
                    raise PageMoved(exc.target or "another page") from exc
                raise
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 403 and expect_markdown and page.rendered_url:
                    markdown_unconfirmed = True
                    continue
                if exc.response.status_code not in (404, 410) or (target == targets[-1] and not moved_to):
                    raise
                continue
            text = raw.decode()
            # A missing Markdown export can return an HTML shell with status 200.
            if expect_markdown and (mime in ("text/html", "application/xhtml+xml") or site._looks_like_html(text)):
                markdown_unconfirmed = True
                if optional and target == targets[-1] and "<form" in text.lower():
                    if site._markdown_has_sign_in_form(text):
                        raise PageMoved("sign-in required")
                continue
            break
        else:
            if moved_to:
                previous = self.published.get(page.path)
                if previous and markdown_unconfirmed:
                    self.retained_paths.add(page.path)
                elif previous:
                    self._verify_removal(previous, checked=targets)
                if page.path not in self.retained_paths:
                    self.replacement_paths.add(self._destinations[moved_to])
                raise PageMoved(moved_to)
            raise SyncFailed()
        # Do not add a second copy when the root selects an already indexed locale.
        if (
            page.path not in self.published
            and urlsplit(page.url).path == "/"
            and canonical_page_url(final) in self._destinations
        ):
            raise PageMoved(final)
        if "\x00" in text:
            raise SyncFailed()
        title = None
        markdown = mime in ("text/markdown", "text/plain", "text/x-markdown") or (
            mime in ("", "application/octet-stream") and final.endswith(".md")
        )
        if mime and not markdown and mime not in ("text/html", "application/xhtml+xml"):
            if optional:
                raise PageMoved("unsupported content type")
            raise SyncFailed()
        if markdown and not site._looks_like_html(text):
            if "<form" in text.lower() and site._markdown_has_sign_in_form(text):
                if optional:
                    raise PageMoved("sign-in required")
                raise SyncFailed()
        else:
            result = site._html(Candidate(page.url), text)
            if not result.ok:
                if optional and result.error:
                    raise PageMoved(result.error)
                raise SyncFailed()
            title, text = result.title, result.content or ""
        first = text.lstrip().partition("\n")[0]
        if not title and first.startswith("# "):
            title = clean_heading(first[2:], page_title=True)
        if not text.strip():
            raise SyncFailed()
        title = (title or page.title or to_site_path(page.path))[:256]
        return replace(page, url=final, title=title, citation_url=self._page_citation(page, final)), text

    def _page_citation(self, page: SourcePage, final: str) -> str:
        rendered = page.rendered_url
        if not rendered:
            return self._citation(final)
        # A missing sitemap alone does not prove the previous citation is dead.
        if rendered in self._historical_citations and final in page.markdown_urls:
            try:
                self._download(rendered)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (404, 410):
                    return self._citation(final)
            except (httpx.HTTPError, site.PublicFetchError, asyncio.TimeoutError, TimeoutError):
                pass
        return page.citation_url

    def _verify_removals(self, pages: dict[str, SourcePage]) -> None:
        """Retain an uncertain omission without blocking independently confirmed removals."""
        sources = {
            url: page.path for page in pages.values() if page.path not in self.exports for url in self._targets(page)
        }
        for path, previous in self.published.items():
            if path in pages or path in self.retained_paths:
                continue
            if previous.url in sources:
                # A standalone Markdown page can acquire a rendered path. Require publication there first.
                self.replacement_paths.add(sources[previous.url])
                continue
            self._verify_removal(previous)

    def _verify_removal(self, previous: SourcePage, *, checked: tuple[str, ...] = ()) -> None:
        """Check historical URLs that were not already tried while fetching a listed alias."""
        targets = dict.fromkeys((*self._targets(previous), previous.url))
        targets.pop(self.base + "/llms-full.txt", None)
        replacements: set[str] = set()
        for target in targets:
            if target in checked:
                continue
            try:
                self._download(target)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (404, 410):
                    continue
            except site.PublicRedirectError as exc:
                if exc.permanent and exc.target:
                    destination = canonical_page_url(exc.target)
                    replacement = self._destinations.get(destination)
                    if replacement and replacement != previous.path:
                        replacements.add(replacement)
                        continue
            except (httpx.HTTPError, site.PublicFetchError, asyncio.TimeoutError, TimeoutError):
                pass
            self.retained_paths.add(previous.path)
            return
        # A retained page does not depend on any of the redirect destinations publishing.
        self.replacement_paths.update(replacements)
