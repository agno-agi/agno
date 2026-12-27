"""Website discovery for the managed page coordinator."""

from __future__ import annotations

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
from agno.knowledge.page.types import SyncFailed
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

    def discover(self) -> dict[str, SourcePage]:
        single_page = self.url.endswith(".md") and not site._is_markdown_index(self.url)
        if single_page and self.public == self.url:
            self.public = self.base
        report = run_coroutine_sync(site._discover(self.url, budget=self.budget, single_page=single_page))
        for issue in report.warnings:
            self._incomplete(issue)
        pages: dict[str, SourcePage] = {}
        self.exports: dict[str, str] = {}
        by_source = {page.markdown_url or page.url: page for page in self.published.values()}
        for candidate in report.pages:
            try:
                source = self._target(candidate.fetch_url or candidate.url)
                path = self._path(candidate.url)
                citation = self._target(candidate.fallback_url or source)
                # A missing sitemap can leave only the Markdown half of a known pair.
                previous = by_source.get(source)
                if (
                    previous
                    and candidate.markdown_url
                    and not candidate.fallback_url
                    and previous.path != path
                    and previous.citation_url.startswith(self.public + "/")
                ):
                    path = previous.path
                    citation = self._target(self.base + previous.citation_url[len(self.public) :])
                if path in pages:
                    raise ValueError("Ambiguous page path")
                relative = citation[len(self.base) :] or "/"
                pages[path] = SourcePage(
                    path,
                    source,
                    candidate.title,
                    self.public + relative,
                    candidate.section,
                    candidate.description,
                    markdown_url=candidate.markdown_url,
                )
            except (ValueError, InvalidPathError):
                self._incomplete("Invalid or ambiguous website page path")
        if not single_page:
            self._supplement(pages)
        if not pages:
            raise SyncFailed()
        if self.complete:
            self._verify_removals(pages)
        return pages

    def _download(
        self, url: str, *, markdown: bool = False, max_bytes: int = site._MAX_BYTES
    ) -> tuple[str, bytes, str]:
        return run_coroutine_sync(
            site._managed_fetch(self._target(url), self.budget, markdown=markdown, max_bytes=max_bytes)
        )

    def _supplement(self, pages: dict[str, SourcePage]) -> None:
        """Use the aggregate export only for pages absent from the individual indexes."""
        url = self.base + "/llms-full.txt"
        try:
            _, raw, mime = self._download(url)
            if mime == "text/html":
                return
            represented = {site._rendered_url(page.url) for page in pages.values()}
            for target, title, text in _export_pages(raw.decode()):
                if not target.startswith(self.base + "/") or is_non_page_file(target):
                    continue
                try:
                    target = self._target(target)
                    relative = target[len(self.base) :]
                    path = self._path(target)
                except (ValueError, InvalidPathError):
                    self._incomplete("Invalid page in website export")
                    continue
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
                pages[path] = SourcePage(path, url, title[:256], self.public + relative, section="")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                self._incomplete("Could not read website export")
        except Exception:
            self._incomplete("Could not read website export")

    def fetch_page(self, page: SourcePage, max_bytes: int) -> tuple[SourcePage, str]:
        if page.path in self.exports:
            text = self.exports[page.path]
        else:
            page, text = self._fetch_individual(page, max_bytes)
        # Bound heading repetition before the chunker builds breadcrumbs for every section.
        headings = 0
        for line in text.splitlines():
            if line.startswith(("# ", "## ", "#\t", "##\t")):
                headings += 1
                if headings > 2000 or len(line) > 2000:
                    raise ValueError("page_heading_limit")
        return page, text

    def _fetch_individual(self, page: SourcePage, max_bytes: int) -> tuple[SourcePage, str]:
        rendered = self.base + page.citation_url[len(self.public) :]
        try:
            final, raw, mime = self._download(page.url, markdown=True, max_bytes=max_bytes)
            text = raw.decode()
            # A missing .md on a client-rendered site can return its HTML shell with status 200.
            fallback = bool(page.markdown_url) and (
                mime in ("text/html", "application/xhtml+xml") or site._looks_like_html(text)
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (404, 410) or not page.markdown_url or rendered == page.url:
                raise
            fallback = True
        if fallback:
            if rendered == page.url:
                raise SyncFailed()
            final, raw, mime = self._download(rendered, max_bytes=max_bytes)
            text = raw.decode()
        if "\x00" in text:
            raise SyncFailed()
        title = None
        markdown = mime in ("text/markdown", "text/plain", "text/x-markdown") or (not mime and final.endswith(".md"))
        if mime and not markdown and mime not in ("text/html", "application/xhtml+xml"):
            raise SyncFailed()
        if markdown and not site._looks_like_html(text):
            if "<form" in text.lower() and site._markdown_has_sign_in_form(text):
                raise SyncFailed()
        else:
            result = site._html(Candidate(page.url), text)
            if not result.ok:
                raise SyncFailed()
            title, text = result.title, result.content or ""
        first = text.lstrip().partition("\n")[0]
        if not title and first.startswith("# "):
            title = clean_heading(first[2:], page_title=True)
        if not text.strip():
            raise SyncFailed()
        return replace(page, url=final, title=(title or page.title or to_site_path(page.path))[:256]), text

    def _verify_removals(self, pages: dict[str, SourcePage]) -> None:
        """Check all omitted pages before allowing the coordinator to prune any of them."""
        sources = {page.url for page in pages.values() if page.path not in self.exports}
        for path, previous in self.published.items():
            if path in pages or previous.url in sources:
                continue
            # Verify both advertised forms. A live rendered page survives a lost Markdown export.
            targets = {previous.url}
            if previous.markdown_url:
                targets.add(previous.markdown_url)
            if previous.citation_url.startswith(self.public + "/"):
                targets.add(self.base + previous.citation_url[len(self.public) :])
            for target in targets:
                try:
                    self._download(target)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code in (404, 410):
                        continue
                except Exception:
                    pass
                self._incomplete(f"Could not confirm removal of {path}")
                return
