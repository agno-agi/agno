"""Bounded discovery and same-origin fetching for documentation page syncs."""

from __future__ import annotations

import ipaddress
import random
import re
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional
from urllib.parse import SplitResult, quote, unquote, urljoin, urlsplit, urlunsplit

import httpx

from agno.fs._paths import normalize_path
from agno.knowledge.page.types import PageMoved, PageNotMarkdown, SyncFailed
from agno.utils.bounded import WorkBudget

_URL_USERINFO = re.compile(r"(?i)(https?://)[^\s/@<>'\"]+@")
_URL_QUERY = re.compile(r"(?i)(https?://[^\s?#<>'\"]*)[?#](?!<redacted>)[^\s<>'\"]*")


def _loggable(text: object, limit: int = 200) -> str:
    """Drop URL credentials, queries and fragments, which can carry tokens, and bound the length."""
    text = _URL_QUERY.sub(r"\1?<redacted>", _URL_USERINFO.sub(r"\1", str(text)))
    return text if len(text) <= limit else text[:limit] + "..."


def page_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/") or "//" in path or "\\" in path:
        raise ValueError("invalid_page_path")
    if re.search(r"%(?![0-9a-fA-F]{2})|%(?:2f|5c|25)", path, re.I):
        raise ValueError("invalid_page_encoding")
    path = unquote(path, errors="strict")
    if "?" in path or "#" in path:
        raise ValueError("invalid_page_path")
    path = "/index.md" if path == "/" else path if path.endswith(".md") else path + ".md"
    return "/" + normalize_path(path[1:])


def page_prefix(prefix: str) -> str:
    if prefix == "/":
        return prefix
    trailing = prefix.endswith("/")
    canonical = page_path(prefix.rstrip("/"))
    if not prefix.endswith(".md"):
        canonical = canonical[:-3]
    return canonical + ("/" if trailing else "")


def source_url(url: str) -> str:
    """Unbound page syncs and source migrations require HTTPS."""
    return _https_url(_source_parts(url))


def _source_parts(url: str) -> SplitResult:
    if not isinstance(url, str) or len(url.encode("utf-8")) > 2048 or any(ord(c) < 33 for c in url):
        raise ValueError("invalid_source_url")
    return urlsplit(url)


def configured_url(url: str) -> str:
    """Validate an explicitly configured documentation URL, including local development sites."""
    parts = _source_parts(url)
    if parts.scheme == "http":
        # Match the entire authority, including the port. Never allow arbitrary
        # private addresses, userinfo, alternate IP spellings or proxy targets.
        if not re.fullmatch(
            r"(?:localhost|127\.0\.0\.1|\[::1\]|host\.docker\.internal)(?::[1-9][0-9]{0,4})?", parts.netloc.lower()
        ):
            raise ValueError("invalid_local_origin")
        if parts.query or parts.fragment or parts.port == 0:
            raise ValueError("invalid_source_url")
        page_path(parts.path or "/")
        return urlunsplit(("http", parts.netloc.lower(), parts.path or "/", "", ""))
    return _https_url(parts)


def _https_url(parts: SplitResult) -> str:
    if parts.scheme != "https" or not parts.hostname or "@" in parts.netloc or parts.query or parts.fragment:
        raise ValueError("invalid_source_url")
    if parts.port not in (None, 443):
        raise ValueError("invalid_source_port")
    page_path(parts.path or "/")
    return urlunsplit(("https", parts.netloc.lower(), parts.path or "/", "", ""))


def _origin(parts: SplitResult) -> str:
    """Compare HTTP(S) origins consistently even with explicit default ports."""
    authority = parts.netloc.lower()
    if (parts.scheme, parts.port) in (("https", 443), ("http", 80)):
        authority = authority.rsplit(":", 1)[0]
    return parts.scheme + "://" + authority


def same_source(first: str, second: str) -> bool:
    """Allow an explicit default port without changing the stored binding."""
    a, b = urlsplit(first), urlsplit(second)
    return _origin(a) == _origin(b) and a.path == b.path


def site_url(url: str, *, resolve_index: bool = False) -> str:
    """Resolve a site root independently of the exact URL used by legacy sync bindings."""
    if not isinstance(url, str) or "?" in url or "#" in url:
        raise ValueError("invalid_source_url")
    url = configured_url(url.rstrip("/"))
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    if resolve_index:
        if path.lower().endswith(".txt") and not path.endswith("/llms.txt"):
            raise ValueError("Pass a documentation site root or its llms.txt index URL")
        path = path.removesuffix("/llms.txt")
    return _origin(parts) + path


# Files an index may link to that can never be a documentation page: API specs,
# data, media and archives. Discovery skips them wherever they point, so a link to
# an OpenAPI spec neither fails as a page nor marks discovery incomplete. Not .js
# or .css: pages can be named like "/guides/node.js".
NON_PAGE_FILE = re.compile(
    r"\.(?:json|ya?ml|xml|csv|tsv|pdf|png|jpe?g|gif|svg|webp|ico|mp3|mp4|webm|wav|zip|gz|tgz|tar|woff2?|ttf)$",
    re.I,
)


def is_non_page_file(url: str) -> bool:
    """True when a link names a file that cannot be a documentation page."""
    return isinstance(url, str) and NON_PAGE_FILE.search(urlsplit(url).path) is not None


def is_excluded_index_link(target: str) -> bool:
    """Fragments and full-site exports are not section indexes, even under _llms/."""
    return "/_snippets/" in target or target.endswith("/llms-full.txt")


@dataclass(frozen=True)
class SourcePage:
    path: str
    url: str
    title: str
    citation_url: str
    section: Optional[str] = None
    description: str = ""
    markdown_urls: tuple[str, ...] = ()
    rendered_url: Optional[str] = None

    def metadata(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"source_url": self.url}
        if self.section is not None:
            data.update(section=self.section, description=self.description)
        if self.markdown_urls or self.rendered_url:
            data.update(markdown_urls=self.markdown_urls, rendered_url=self.rendered_url)
        return data


def _retry_after_seconds(value: Optional[str]) -> Optional[float]:
    """Seconds requested by a Retry-After header (delta-seconds or HTTP date), if valid."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


class PageSource:
    use_published_pages = False
    verify_removals = True
    index_only = False
    max_pages = 20_000
    max_indexes = 100
    max_depth = 3
    max_index_bytes = 8 * 1024 * 1024
    max_page_bytes = 4 * 1024 * 1024
    # Transient failures (connection resets, timeouts, 429/5xx) arrive in bursts during
    # a full sync, so retries back off for several seconds, within each fetch's deadline.
    fetch_attempts = 5
    retry_base_seconds = 0.5
    retry_max_seconds = 4.0
    retry_after_max_seconds = 10.0
    # A stalled connection (seen as a TLS handshake that hangs, then resets) must not
    # consume the whole fetch deadline: each attempt gets its own bound so a retry on
    # a fresh connection still fits. Healthy page fetches take well under a second.
    connect_timeout_seconds = 5.0
    attempt_timeout_seconds = 10.0

    def __init__(self, url: str, public_url: Optional[str], budget: WorkBudget, *, local_origin: Optional[str] = None):
        from agno.knowledge.reader.llms_txt_reader import LLMsTxtReader

        self.local_origin = local_origin
        # Keep the index spelling used by existing source bindings.
        self._validate_url = configured_url if local_origin is not None else source_url
        self.url = self._validate_url(url)
        parts = urlsplit(self.url)
        self._origin = _origin(parts)
        if local_origin is not None and (parts.scheme != "http" or self._origin != local_origin):
            raise ValueError("invalid_local_origin")
        self.base = self.url.rsplit("/", 1)[0]
        self.public = self._validate_url(public_url or self.base).rstrip("/")
        self.origin = parts.netloc
        self.budget = budget
        self.published: Dict[str, SourcePage] = {}
        self.retained_paths: set[str] = set()
        self.replacement_paths: set[str] = set()
        self.complete = True
        self.issues: List[str] = []
        self.issue_count = 0
        self.issue_codes: set[str] = set()
        self.reader = LLMsTxtReader(skip_optional=False)
        self._index_redirects: Dict[str, str] = {}
        self._index_prefixes: tuple[str, ...] = (self.base + "/_llms/",)

    def _incomplete(self, issue: str, code: str = "invalid_index_entry") -> None:
        """Mark discovery incomplete and keep a bounded sample of reasons for the warning."""
        self.complete = False
        self.issue_count += 1
        self.issue_codes.add(code)
        if len(self.issues) < 20:
            self.issues.append(_loggable(issue, limit=1000))

    def _target(self, url: str) -> str:
        target = self._validate_url(url)
        parts = urlsplit(target)
        if _origin(parts) != self._origin:
            raise ValueError("invalid_source_destination")
        return urlunsplit(parts._replace(netloc=self.origin))

    def _is_index(self, target: str) -> bool:
        return target.endswith("/llms.txt") or target.startswith(self._index_prefixes)

    def _request_url(self, url: str, parts: SplitResult) -> str:
        if self.local_origin is not None:
            # Only Docker's host alias needs the system resolver. Pin localhost
            # directly and keep the configured Host header for virtual hosts.
            if parts.hostname == "localhost":
                return url.replace("http://localhost", "http://127.0.0.1", 1)
            return url

        from dns.resolver import NoAnswer, Resolver

        resolver = Resolver()
        addresses: list[str] = []
        assert parts.hostname is not None
        for family in ("A", "AAAA"):
            try:
                answers = resolver.resolve(parts.hostname, family, lifetime=min(3, self.budget.remaining()))
                addresses.extend(str(answer) for answer in answers)
            except NoAnswer:
                continue
        if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise SyncFailed()
        address = addresses[0]
        authority = "[" + address + "]" if ":" in address else address
        return urlunsplit(("https", authority, parts.path, "", ""))

    def fetch(self, url: str, max_bytes: int) -> str:
        """Pin validated DNS answers to the connection while retaining TLS hostname checks."""
        url = self._target(url)
        deadline = time.monotonic() + min(30, self.budget.remaining())
        for attempt in range(self.fetch_attempts):
            current = url
            try:
                for redirect in range(4):
                    self.budget.remaining()
                    if self.index_only and not self._is_index(current):
                        raise SyncFailed()
                    if self._is_index(url) and is_excluded_index_link(current.removeprefix(self.base)):
                        raise SyncFailed()
                    parts = urlsplit(current)
                    pinned = self._request_url(current, parts)
                    remaining = min(deadline - time.monotonic(), self.budget.remaining())
                    if remaining <= 0:
                        raise TimeoutError()
                    attempt_timeout = min(remaining, self.attempt_timeout_seconds)
                    timeout = httpx.Timeout(attempt_timeout, connect=min(self.connect_timeout_seconds, attempt_timeout))
                    with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                        with client.stream(
                            "GET",
                            pinned,
                            headers={"Host": self.origin},
                            extensions={"sni_hostname": parts.hostname},
                        ) as response:
                            if response.is_redirect:
                                if self.local_origin is not None:
                                    raise SyncFailed()
                                location = urljoin(current, response.headers["location"])
                                if url.endswith(".md"):
                                    # A listed Markdown page that now redirects to another host, to a
                                    # section of another page, or to a non-Markdown URL (which serves
                                    # HTML) is an alias, not a page of this source. A move to another
                                    # Markdown URL on the same host is followed.
                                    target = urlsplit(location)
                                    if target.scheme != "https":
                                        raise SyncFailed()
                                    if _origin(target) != self._origin or not target.path.endswith(".md"):
                                        raise PageMoved(location)
                                    location = urlunsplit(target._replace(fragment=""))
                                if redirect == 3:
                                    raise SyncFailed()
                                try:
                                    current = self._target(location)
                                except ValueError as exc:
                                    raise SyncFailed() from exc
                                continue
                            response.raise_for_status()
                            content_type = response.headers.get("content-type", "").lower()
                            if self.local_origin is not None and content_type.startswith("text/html"):
                                raise SyncFailed()
                            if url.endswith(".md") and content_type.startswith("text/html"):
                                raise PageNotMarkdown()
                            body = bytearray()
                            for chunk in response.iter_bytes():
                                self.budget.remaining()
                                if time.monotonic() > deadline or len(body) + len(chunk) > max_bytes:
                                    raise SyncFailed()
                                body.extend(chunk)
                            content = body.decode("utf-8", errors="strict")
                            if current != url and self._is_index(url):
                                self._index_redirects[url] = current
                            return content
                raise SyncFailed()
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
                httpx.HTTPStatusError,
            ) as exc:
                delay = self._retry_delay(attempt, exc)
                if delay is None:
                    raise SyncFailed() from exc
                # Never sleep past the fetch deadline; fail now with the transport cause.
                if time.monotonic() + delay >= deadline:
                    raise SyncFailed() from exc
                if self.budget.cancelled.wait(min(delay, self.budget.remaining())):
                    self.budget.remaining()
        raise SyncFailed()

    @classmethod
    def _retry_delay(cls, attempt: int, exc: Exception) -> Optional[float]:
        """Return a bounded delay for a transient failure or None to stop retrying."""
        if attempt >= cls.fetch_attempts - 1:
            return None
        if isinstance(exc, httpx.HTTPStatusError):
            status = exc.response.status_code
            if status != 429 and status < 500:
                return None
            after = _retry_after_seconds(exc.response.headers.get("retry-after"))
            if after is not None:
                return min(after, cls.retry_after_max_seconds)
        backoff = min(cls.retry_base_seconds * 2**attempt, cls.retry_max_seconds)
        # Jitter keeps concurrent page fetches from retrying in lockstep.
        return backoff * random.uniform(0.5, 1.0)

    def fetch_page(self, page: SourcePage, max_bytes: int) -> tuple[SourcePage, str]:
        """A website may learn the title and actual source only after fetching."""
        return page, self.fetch(page.url, max_bytes)

    def discover(self) -> Dict[str, SourcePage]:
        pages: Dict[str, SourcePage] = {}
        visited: set[str] = set()
        collisions: set[str] = set()

        def visit(index: str, depth: int) -> None:
            if index in visited:
                return
            if depth > self.max_depth or len(visited) >= self.max_indexes:
                self._incomplete(f"{index}: skipped, nested index limit reached", "index_limit")
                return
            visited.add(index)
            try:
                content = self.fetch(index, self.max_index_bytes)
            except Exception as exc:
                self._incomplete(
                    f"{index}: fetch failed ({type(exc).__name__}: {_loggable(exc)})", "index_fetch_failed"
                )
                return
            # The reader's parser accepts sectioned indexes. A leading section also
            # exposes flat indexes without dropping their links as overview text.
            # Resolve relative links at the final index URL without changing the collection binding.
            base_url = self._index_redirects.pop(index, index)
            # A nested or redirected llms.txt can have its own sibling _llms/ directory.
            if base_url != self.url and base_url.startswith(self.base + "/") and base_url.endswith("/llms.txt"):
                self._index_prefixes += (base_url.removesuffix("llms.txt") + "_llms/",)
            _, entries, issues = self.reader._parse_index("## Pages\n" + content, base_url, line_offset=-1)
            for issue in issues:
                self._incomplete(f"{index} {issue}")
            if not entries:
                self._incomplete(f"{index}: no page links found", "empty_index")
            for entry in entries:
                try:
                    if is_non_page_file(entry.url):
                        continue
                    target = self._target(entry.url)
                    if target == self.base:
                        target += "/"
                    if not target.startswith(self.base + "/"):
                        raise ValueError("invalid_source_destination")
                    relative = target[len(self.base) :]
                    if is_excluded_index_link(relative):
                        continue
                    if self._is_index(target):
                        queue.append((target, depth + 1))
                        continue
                    # Fumadocs links can identify the rendered page through an
                    # llms.mdx route while its resolved Markdown is served at .md.
                    if relative.startswith("/llms.mdx/"):
                        relative = relative[len("/llms.mdx") :]
                        base_path = urlsplit(self.base).path.rstrip("/")
                        if base_path and (relative == base_path or relative.startswith(base_path + "/")):
                            relative = relative[len(base_path) :] or "/"
                        target = self.base + relative
                    path = page_path(relative)
                    if len(entry.title) > 512:
                        raise ValueError("title_too_long")
                    citation = self.public + ("/" if path == "/index.md" else quote(path[:-3], safe="/"))
                    self._validate_url(citation)
                    fetch_url = (
                        self.base + "/index.md"
                        if relative == "/"
                        else target
                        if target.endswith(".md")
                        else target + ".md"
                    )
                    page = SourcePage(path, fetch_url, entry.title, citation)
                    if path in collisions:
                        raise ValueError("page_path_collision")
                    if path in pages and pages[path].url == page.url:
                        continue
                    if path in pages:
                        collisions.add(path)
                        del pages[path]
                        raise ValueError("page_path_collision")
                    if len(pages) >= self.max_pages and path not in pages:
                        self._incomplete(
                            f"page limit of {self.max_pages} reached at {_loggable(entry.url)}", "page_limit"
                        )
                        continue
                    pages[path] = page
                except Exception as exc:
                    self._incomplete(f"{index}: {_loggable(entry.url)} rejected ({_loggable(exc)})")

        # Breadth-first, so each nested index is reached at its shallowest depth: a root
        # that lists every sub-index directly stays within max_depth however deep the
        # sub-indexes link to each other.
        queue: deque[tuple[str, int]] = deque([(self.url, 0)])
        while queue:
            visit(*queue.popleft())
        if not pages:
            raise SyncFailed()
        return pages
