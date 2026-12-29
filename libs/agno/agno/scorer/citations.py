"""Inspect Markdown citations without dereferencing generated URLs."""

from __future__ import annotations

import asyncio
import re
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any, Literal, Optional, Sequence
from urllib.parse import unquote, urlsplit

from agno.scorer.base import AnyRunOutput, Score, _EvidenceProblem

SOURCES_LINE = re.compile(r"^Sources:[ \t]*(?P<content>.*?)[ \t]*$", re.MULTILINE)
SOURCE_LIKE_LINE = re.compile(r"^[ \t]*sources[ \t]*:", re.MULTILINE | re.IGNORECASE)
MARKDOWN_LINK = re.compile(r"\[(?P<label>[^\]\n]+)\]\((?P<url>[^)\s]+)\)")
VISIBLE_URL = re.compile(r"<(?P<autolink>https?://[^<>\s]+)>|(?P<bare>https?://[^\s<]+)")


class _RevisionError(RuntimeError):
    """The source the model saw cannot be verified."""


@dataclass
class CitationInspection:
    """Parsed citations plus every deterministic contract violation."""

    paths: list[str]
    source_urls: list[str]
    inline_urls: list[str]
    problems: list[str]
    has_citations: bool

    def resolve(self, knowledge: Any, *, max_evidence_chars: int = 72000) -> list[dict[str, str]]:
        """Read cited published pages at pinned revisions."""
        return asyncio.run(self.aresolve(knowledge, max_evidence_chars=max_evidence_chars))

    async def aresolve(self, knowledge: Any, *, max_evidence_chars: int = 72000) -> list[dict[str, str]]:
        return await self._read_documents(knowledge, max_evidence_chars, None)

    async def _read_documents(
        self, knowledge: Any, max_evidence_chars: int, revisions: Optional[dict[str, set[str]]]
    ) -> list[dict[str, str]]:
        """Read only validated site paths. An optional uncited answer returns no pages."""
        from agno.knowledge.page import to_page_path

        if self.problems:
            raise _EvidenceProblem(", ".join(self.problems))
        if type(max_evidence_chars) is not int or max_evidence_chars <= 0:
            raise _EvidenceProblem("max_evidence_chars must be positive")
        remaining = max_evidence_chars
        documents = []
        for path in self.paths:
            key = to_page_path(path)
            if remaining <= 0:
                raise _EvidenceProblem("evidence exceeds max_evidence_chars")
            if revisions is None:
                first = await knowledge.aread_page(key, max_chars=1)
                if not first or not first.revision:
                    raise _EvidenceProblem(f"missing revision for {path}")
                revision = first.revision
            else:
                observed = revisions.get(path, set())
                if len(observed) != 1:
                    state = "conflicting" if observed else "unobserved"
                    raise _RevisionError(f"{state} revision for {path}")
                revision = next(iter(observed))
            body = await knowledge.aread_full_page(key, revision=revision, max_chars=remaining)
            if body is None or len(body) > remaining:
                raise _EvidenceProblem(f"evidence exceeds max_evidence_chars at {path}")
            if not body.strip():
                raise _EvidenceProblem(f"empty evidence at {path}")
            remaining -= len(body)
            documents.append({"path": path, "revision": revision, "text": body})
        return documents


def _mask_markdown_code(markdown: str) -> str:
    """Blank fenced and indented code with spaces and inline code with a filler, preserving offsets."""
    masked = list(markdown)
    in_fence: tuple[str, int, int] | None = None
    offset = 0
    for line in markdown.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        quote = re.match(r"(?: {0,3}>[ \t]?)+", content)
        depth = quote.group().count(">") if quote else 0
        block = content[quote.end() :] if quote else content
        if in_fence is not None and depth < in_fence[2]:
            in_fence = None  # The enclosing block quote ended.
        if in_fence is not None:
            marker, minimum, opening_depth = in_fence
            closing = re.match(rf" {{0,3}}{re.escape(marker)}{{{minimum},}}[ \t]*$", block)
            masked[offset : offset + len(content)] = " " * len(content)
            if closing and depth == opening_depth:
                in_fence = None
        else:
            opening = re.match(r" {0,3}(?P<fence>`{3,}|~{3,})", block)
            if opening:
                fence = opening.group("fence")
                in_fence = (fence[0], len(fence), depth)
                masked[offset : offset + len(content)] = " " * len(content)
            elif block.startswith(("    ", "\t")):
                masked[offset : offset + len(content)] = " " * len(content)
        offset += len(line)

    text = "".join(masked)
    position = 0
    while position < len(text):
        start = text.find("`", position)
        if start < 0:
            break
        if _escaped(text, start):
            position = start + 1
            continue
        opening_end = start + 1
        while opening_end < len(text) and text[opening_end] == "`":
            opening_end += 1
        opening_length = opening_end - start
        cursor = opening_end
        end = -1
        while cursor < len(text):
            closing_start = text.find("`", cursor)
            if closing_start < 0:
                break
            closing_end = closing_start + 1
            while closing_end < len(text) and text[closing_end] == "`":
                closing_end += 1
            if closing_end - closing_start == opening_length:
                end = closing_end
                break
            cursor = closing_end
        if end < 0:
            position = opening_end
            continue
        for index in range(start, end):
            # A visible filler, not a space: an inline code span is text a citation may follow.
            if masked[index] not in "\r\n":
                masked[index] = "x"
        text = "".join(masked)
        position = end
    return "".join(masked)


def _escaped(text: str, index: int) -> bool:
    prefix = text[:index]
    return (len(prefix) - len(prefix.rstrip("\\"))) % 2 == 1


def _ignored(markdown: str, link_start: int) -> bool:
    return _escaped(markdown, link_start) or (
        link_start > 0 and markdown[link_start - 1] == "!" and not _escaped(markdown, link_start - 1)
    )


def _inside_any(span: tuple[int, int], containers: list[tuple[int, int]]) -> bool:
    # A bare-URL match can absorb punctuation after a Markdown destination's
    # closing parenthesis, so its end may extend beyond the containing link.
    return any(start <= span[0] < end for start, end in containers)


def _visible_url(match: re.Match[str]) -> str:
    if match.group("autolink") is not None:
        return match.group("autolink")
    # Adjacent sentence punctuation is not part of a bare URL destination.
    return match.group("bare").rstrip(".,;:!?)]}'\"")


def _resolve_url(url: str, base_url: str, strip_suffix: str) -> tuple[str, str] | None:
    """Return (site path, canonical URL), or None when URL is outside the configured prefix."""
    base = base_url.rstrip("/")
    try:
        base_parts = urlsplit(base)
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != base_parts.scheme or parts.netloc != base_parts.netloc:
        return None

    base_path = base_parts.path.rstrip("/")
    path = parts.path
    if path != base_path and not path.startswith(base_path + "/"):
        return None
    relative = path[len(base_path) :]
    decoded_segments = unquote(relative).split("/")
    if (
        "\\" in unquote(relative)
        or "//" in unquote(relative)
        or any(segment in {".", ".."} for segment in decoded_segments)
    ):
        return None

    normalized = path.rstrip("/")
    if strip_suffix and normalized.endswith(strip_suffix):
        normalized = normalized.removesuffix(strip_suffix)
    site_path = normalized[len(base_path) :] or "/"
    canonical = base if site_path == "/" else base + site_path
    return site_path, canonical


def _follows_a_claim(body: str, start: int) -> bool:
    """A marker sits beside the sentence it supports: text earlier on the same line, then spaces,
    then the marker. A marker that opens a line (after a paragraph or a code block) supports nothing."""
    line_start = body.rfind("\n", 0, start) + 1
    return bool(body[line_start:start].strip())


_inspections: ContextVar[dict[tuple[Any, ...], CitationInspection] | None] = ContextVar(
    "citation_inspections", default=None
)


@dataclass(frozen=True)
class CitationScorer:
    """Validate numbered evidence with a final Sources line, or ordinary inline Markdown links."""

    base_url: str
    style: Literal["numbered", "markdown"] = "numbered"
    require_sources: bool = True
    allowed_links: Sequence[str] = ()
    canonical: bool = True
    strip_suffix: str = ""
    path_pattern: Optional[str] = None
    name: Optional[str] = None

    def __post_init__(self) -> None:
        base = urlsplit(self.base_url)
        if base.scheme not in ("http", "https") or not base.hostname or base.username or base.query or base.fragment:
            raise ValueError("provide an HTTP(S) origin with an optional path prefix")
        if self.style not in ("numbered", "markdown"):
            raise ValueError("style must be numbered or markdown")

    def inspect(self, output: str) -> CitationInspection:
        cache = _inspections.get()
        if cache is None:
            return self._parse(output)
        key = (id(self), tuple(self.allowed_links), output)
        if key not in cache:
            cache[key] = self._parse(output)
        return deepcopy(cache[key])

    def _parse(self, output: str) -> CitationInspection:
        output = output.replace("\r\n", "\n").replace("\r", "\n")
        visible = _mask_markdown_code(output)
        problems: list[str] = []
        numbered = self.style == "numbered"
        lines = list(SOURCES_LINE.finditer(visible)) if numbered else []
        if numbered and len(list(SOURCE_LIKE_LINE.finditer(visible))) != len(lines):
            problems.append("malformed Sources: line")
        body = SOURCES_LINE.sub("", visible) if numbered else visible
        links = list(MARKDOWN_LINK.finditer(body))
        inline_urls: list[str] = []
        source_urls: list[str] = []
        paths: list[str] = []
        numbers: dict[str, int] = {}

        def check(url: str) -> None:
            resolved = _resolve_url(url, self.base_url, self.strip_suffix)
            if resolved is None:
                problems.append(f"link outside allowed URL prefix: {url}")
                return
            path, canonical = resolved
            if path not in paths:
                paths.append(path)
            if self.canonical and url != canonical:
                problems.append(f"link is not canonical: {url} (use {canonical})")

        for match in links:
            url = match["url"]
            if _ignored(body, match.start()) or (url in self.allowed_links and not match["label"].isdigit()):
                continue
            label = match["label"]
            if numbered and not label.isdigit():
                if url.startswith("/") or _resolve_url(url, self.base_url, self.strip_suffix):
                    problems.append(f"link is not a numeric citation: {url}")
                continue
            inline_urls.append(url)
            check(url)
            number = numbers.setdefault(url, len(numbers) + 1)
            if numbered:
                if label.startswith("0"):
                    problems.append("citation number must not have a leading zero")
                if not _follows_a_claim(body, match.start()):
                    problems.append(f"citation [{label}] is not immediately after a claim")
                if label != str(number):
                    problems.append(f"citation [{label}] should be [{number}] by first occurrence")

        spans = [m.span() for m in links]
        for match in VISIBLE_URL.finditer(body):
            url = _visible_url(match)
            if (
                not _inside_any(match.span(), spans)
                and url not in self.allowed_links
                and _resolve_url(url, self.base_url, self.strip_suffix)
            ):
                problems.append(f"bare URL is not a citation: {url}")
        marker_pattern = r"\[\d+\]" if numbered else r"\[\d+\]\("
        for marker in re.finditer(marker_pattern, body):
            if not _ignored(body, marker.start()) and not _inside_any(marker.span(), spans):
                problems.append("malformed inline citation")

        if lines:
            last = lines[-1]
            if len(lines) > 1:
                problems.append("multiple Sources: lines")
            if output[last.end() :].strip():
                problems.append("Sources: is not the last line")
            content = last["content"]
            sources = list(MARKDOWN_LINK.finditer(content))
            if not sources or ", ".join(m.group() for m in sources) != content:
                problems.append("Sources: line must contain only comma-separated Markdown links")
            for source in sources:
                if not any(ch.isalpha() for ch in source["label"]):
                    problems.append("source needs a descriptive title")
                url = source["url"]
                check(url)
                if url in source_urls:
                    problems.append(f"duplicate source URL: {url}")
                source_urls.append(url)
                if url not in numbers:
                    problems.append(f"source URL is not cited inline: {url}")
            for url in numbers:
                if url not in source_urls:
                    problems.append(f"citation URL is missing from Sources: {url}")
            if source_urls != list(numbers):
                problems.append("Sources: URLs must match citation first-use order")
        elif numbered and (self.require_sources or inline_urls):
            problems.append("no Sources: line")
        if not inline_urls and (self.require_sources or lines):
            problems.append("no inline citations")
        if self.path_pattern and not any(re.search(self.path_pattern, p) for p in paths):
            problems.append("no cited path matches the required pattern")
        return CitationInspection(
            paths, source_urls, inline_urls, problems, bool(lines or inline_urls or SOURCE_LIKE_LINE.search(visible))
        )

    def score(self, run: AnyRunOutput, expected: Any = None) -> Score:
        report = self.inspect(run.get_content_as_string() if run.content is not None else "")
        return Score(
            float(not report.problems), not report.problems, ", ".join(report.problems) or None, asdict(report)
        )

    async def ascore(self, run: AnyRunOutput, expected: Any = None) -> Score:
        return self.score(run, expected)


def inspect_citations(output: str, base_url: str, **options: Any) -> CitationInspection:
    """Inspect answer links with the same policy as CitationScorer."""
    return CitationScorer(base_url, **options).inspect(output)
