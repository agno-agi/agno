"""Per-turn evidence from the published page index."""

from __future__ import annotations

import asyncio
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from html import escape
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Literal, Optional, Union

from agno.knowledge.page.search import (
    PageSearchResult,
    SearchResultFormat,
    _asearch_pages,
    _normalize,
    _search_pages,
    to_page_path,
)
from agno.knowledge.page.types import SearchUnavailable
from agno.utils.log import log_debug

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.page.search import CompactHit, ConfidenceHit
    from agno.run.base import RunContext


@dataclass
class EvidencePage:
    path: str
    url: str
    title: str
    revision: Optional[str]
    body: str
    coverage: Literal["full", "excerpts"] = "excerpts"
    unavailable: bool = False

    def _complete(self, text: Optional[str], remaining: int) -> None:
        if text is not None and len(text) <= remaining:
            self.body = text
            self.coverage = "full"


@dataclass(frozen=True)
class PageEvidence:
    """The exact ranked search and its selected pages. A failed search has no result."""

    search: Optional[PageSearchResult] = None
    pages: tuple[EvidencePage, ...] = ()
    error: Optional[str] = None

    def render(self) -> str:
        """Render documentation as evidence, protecting the page delimiters in literal examples."""
        if self.error:
            return f"error: {self.error}"
        if self.search is None:
            return ""
        blocks = []
        if self.search.get("truncated"):
            blocks.append("Search results are truncated.")
        if self.search.get("omitted_count"):
            blocks.append(f"{self.search['omitted_count']} ranked result(s) omitted.")
        if self.search.get("partial"):
            blocks.append("Search results are partial.")
        if self.search.get("warnings"):
            blocks.append("Search warnings: " + ", ".join(self.search["warnings"]))
        if not self.pages:
            blocks.append("No results.")
        for page in self.pages:
            body = re.sub(r"<(?=/?page\b)", "&lt;", page.body, flags=re.IGNORECASE)
            if page.unavailable:
                body = "Full-page expansion unavailable. Using excerpts returned by search.\n\n" + body
            blocks.append(
                f'<page title="{escape(page.title)}" url="{escape(page.url)}" '
                f'path="{escape(page.path)}" coverage="{page.coverage}">\n{body}\n</page>'
            )
        return "\n\n".join(blocks)


# Charge for the UTF-8 identifiers and a fixed allowance per dictionary entry
# so many short paths cannot consume disproportionate memory.
_MAX_REVISION_BYTES = 1024 * 1024


class _PageRevisions(dict[str, set[str]]):
    used = 0
    overflowed = False

    def record(self, path: str, revision: Optional[str]) -> None:
        seen = self.get(path)
        if not revision or (seen and (revision in seen or len(seen) == 2)):
            return  # Two distinct revisions already establish a conflict.
        if self.overflowed and seen is None:
            return  # A later read cannot recover a discarded observation.
        cost = len(revision.encode()) + (256 + len(path.encode()) if seen is None else 0)
        if self.used + cost > _MAX_REVISION_BYTES:
            self.overflowed = True
            # If the second revision did not fit, the first alone is unsafe.
            self.pop(path, None)
            return
        self.used += cost
        self.setdefault(path, set()).add(revision)


@dataclass
class _PageObservation:
    """Transient, private to one turn. Neither the evidence nor the rendered text goes into session metadata."""

    evidence: Optional[PageEvidence] = None
    rendered: Optional[str] = None
    duration_ms: Optional[float] = None
    revisions: _PageRevisions = field(default_factory=_PageRevisions)


# A child task inherits the scope, but never the parent's observation.
_observations: ContextVar[Optional[dict[str, _PageObservation]]] = ContextVar("page_observations", default=None)


def _observation(run_context: Any) -> Optional[_PageObservation]:
    observations = _observations.get()
    if observations is None or not getattr(run_context, "run_id", None):
        return None
    return observations.setdefault(run_context.run_id, _PageObservation())


def _record_revisions(run_context: Any, revisions: Iterable[tuple[str, Optional[str]]] = ()) -> None:
    """Even an empty tracker requires pinned evidence after a failed lookup."""
    output = run_context._reference_output() if hasattr(run_context, "_reference_output") else None
    observation = _observation(run_context)
    if output is None and observation is None:
        return
    tracker = observation.revisions if observation is not None else _PageRevisions()
    if output is not None:
        tracker = vars(output).setdefault("_page_revisions", tracker)
    for path, revision in revisions:
        tracker.record(path, revision)
        if observation is not None and observation.revisions is not tracker:
            observation.revisions.record(path, revision)


def _group(result: PageSearchResult, hits: Optional[Iterable[Union[CompactHit, ConfidenceHit]]] = None) -> PageEvidence:
    groups: dict[tuple[str, Optional[str]], list[Union[CompactHit, ConfidenceHit]]] = {}
    for hit in result["results"] if hits is None else hits:
        groups.setdefault((hit["path"], hit.get("revision")), []).append(hit)
    pages = tuple(
        EvidencePage(
            path=path,
            revision=revision,
            url=sections[0]["url"],
            title=sections[0]["title"].split(" › ", 1)[0],
            body="\n\n[...]\n\n".join(f"## {s['title']}\n\n{s['content']}" for s in sections),
        )
        for (path, revision), sections in groups.items()
    )
    return PageEvidence(result, pages)


def _fit(evidence: PageEvidence, renderer: Callable[[PageEvidence], str], max_chars: int) -> tuple[PageEvidence, str]:
    """Fit the wrapped message, retaining the exact ranked search for evaluation."""
    from agno.run._context import _format_context

    def remaining(text: str) -> int:
        return max_chars - len(_format_context(text) or "")

    text = renderer(evidence)
    if remaining(text) >= 0:
        return evidence, text

    result = evidence.search
    # A user renderer may be stateful or serialize the entire search. Never retry or slice it.
    if renderer is not PageEvidence.render or result is None or not evidence.pages:
        log_debug("Omitting page context that exceeds max_tokens")
        return PageEvidence(search=result, error=evidence.error), ""

    # Give each path a turn before taking more sections from the same page.
    seen: set[str] = set()
    first: list[Union[CompactHit, ConfidenceHit]] = []
    rest: list[Union[CompactHit, ConfidenceHit]] = []
    for hit in result["results"]:
        (rest if hit["path"] in seen else first).append(hit)
        seen.add(hit["path"])

    reads = {(p.path, p.revision): p for p in evidence.pages if p.coverage == "full" or p.unavailable}

    def page_size(page: EvidencePage) -> int:
        return len(_format_context(PageEvidence(result, (page,)).render()) or "")

    def pack(hits: list[Union[CompactHit, ConfidenceHit]]) -> PageEvidence:
        packed = _group(result, hits)
        if not reads:
            return packed
        for page in packed.pages:
            read = reads.get((page.path, page.revision))
            if read is None:
                continue
            # Reserve warnings before trimming. Indexed excerpts can repeat titles and
            # introductions, so the full page may already be the smaller choice.
            if read.unavailable:
                page.unavailable = True
            elif page_size(read) <= page_size(page):
                page.body, page.coverage = read.body, "full"
        return packed

    selected: list[Union[CompactHit, ConfidenceHit]] = []
    for hit in first + rest:
        if remaining(pack([*selected, hit]).render()) >= 0:
            selected.append(hit)
            continue

        # Reserve the citation and ellipsis. Escaping literal delimiters can take extra space.
        partial = hit.copy()
        partial["content"] = " …"
        size = min(len(hit["content"]), remaining(pack([*selected, partial]).render()))
        while size >= 192:  # Keep at least 48 estimated tokens of a shortened section.
            partial["content"] = hit["content"][:size] + " …"
            space = remaining(pack([*selected, partial]).render())
            if space >= 0:
                selected.append(partial)
                break
            size += space
        else:
            continue  # A shorter citation on the next page may fit.
        break

    packed = pack(selected)
    # Use any remaining space for larger full pages, in rank order.
    for page in packed.pages:
        read = reads.get((page.path, page.revision))
        if read and read.coverage == "full" and page.coverage == "excerpts":
            original = page.body
            page.body, page.coverage = read.body, "full"
            if remaining(packed.render()) < 0:
                page.body, page.coverage = original, "excerpts"
    return packed, packed.render() if packed.pages else ""


def _text(content: Any) -> str:
    """Extract only explicit user text. Never stringify files, images or arbitrary inputs."""
    from agno.models.message import Message

    if (
        isinstance(content, list)
        and content
        and (isinstance(content[0], Message) or isinstance(content[0], dict) and "role" in content[0])
    ):
        # Match the current user message selected by the turn context lifecycle.
        for item in reversed(content):
            role = item.get("role") if isinstance(item, dict) else getattr(item, "role", None)
            if role == "assistant":
                return ""
            if role == "user":
                content = item
                break
        else:
            return ""
    if isinstance(content, Message):
        if content.role != "user" or not content.add_to_agent_memory or content.from_history:
            return ""
        content = content.content
    elif isinstance(content, dict):
        if content.get("role") != "user" or content.get("from_history") or content.get("add_to_agent_memory") is False:
            return ""
        content = content.get("content")
    if isinstance(content, list):
        content = " ".join(
            part["text"]
            for part in content
            if isinstance(part, dict)
            and part.get("type") in ("text", "input_text")
            and isinstance(part.get("text"), str)
        )
    return _normalize(content)


def _previous_question(session: Any, run_context: Optional[RunContext]) -> str:
    from agno.run.base import HISTORY_SKIP_STATUSES

    user_id = run_context.user_id if run_context else session.user_id
    if run_context and (session.session_id != run_context.session_id or session.user_id not in (None, user_id)):
        return ""
    for run in reversed(session.runs or []):
        if run.parent_run_id is not None or run.status in HISTORY_SKIP_STATUSES:
            continue
        if run.session_id not in (None, session.session_id) or run.user_id not in (None, user_id):
            continue
        if run_context and run.run_id == run_context.run_id:
            continue
        # Rendered messages can include resolved state, references and private dependencies.
        # Prefer the original input, including when message storage is disabled.
        if run.input is not None:
            question = _text(run.input.input_content)
            if question:
                return question
            continue
        # Older runs can have messages alone. Skip generated and augmented messages.
        for message in reversed(run.messages or []):
            question = _text(message)
            if question and not any(
                tag in question.lower() for tag in ("<context>", "<additional context>", "<references>")
            ):
                return question
    return ""


@dataclass(frozen=True)
class PageContext:
    """Stateless Agent and Team provider. expand/aexpand also accept a saved compact result."""

    knowledge: Knowledge
    search_result_format: SearchResultFormat
    include_previous_query: bool
    expand_pages: bool
    max_page_chars: int
    expansion_timeout: Optional[float]
    renderer: Callable[[PageEvidence], str]
    max_tokens: Optional[int] = None

    def __post_init__(self) -> None:
        if self.max_tokens is not None and (type(self.max_tokens) is not int or self.max_tokens <= 0):
            raise ValueError("max_tokens must be a positive integer or None")

    def _query(
        self, run_input: Any, session: Any, run_context: Optional[RunContext]
    ) -> tuple[str, Optional[list[str]]]:
        current = _text(getattr(run_input, "input_content", None))
        if current and self.include_previous_query and session is not None:
            previous = _previous_question(session, run_context)
            if previous and previous.casefold() != current.casefold():
                return current, [previous, f"{previous} {current}"]
        return current, None

    def _reads(self, evidence: PageEvidence) -> Iterator[tuple[EvidencePage, int, float]]:
        """Resume after each read so the chosen body determines the next page's allowance."""
        if not self.expand_pages:
            return
        remaining = self.max_page_chars
        deadline = time.monotonic() + self.expansion_timeout if self.expansion_timeout is not None else None
        for page in evidence.pages:
            timeout = min(2.0, deadline - time.monotonic()) if deadline is not None else 2.0
            if not isinstance(page.revision, str) or not page.revision.strip() or timeout <= 0:
                page.unavailable = True
            elif remaining > 0:
                yield page, remaining, timeout
            remaining -= len(page.body)

    def expand(self, result: PageSearchResult) -> PageEvidence:
        """Group and expand ranked hits without another search."""
        evidence = _group(result)
        for page, remaining, timeout in self._reads(evidence):
            try:
                path = to_page_path(page.path)
                if self.expansion_timeout is not None:
                    # Saved results may be expanded on a cold collection. Bound our wait
                    # for shared setup without cancelling it for concurrent callers.
                    start = time.monotonic()
                    self.knowledge._ensure_page_setup(timeout=timeout)
                    timeout -= time.monotonic() - start
                    if timeout <= 0:
                        page.unavailable = True
                        continue
                text = self.knowledge.read_full_page(path, revision=page.revision, max_chars=remaining, timeout=timeout)
            except Exception as exc:
                # A failed optional read must not discard other pages or expose storage errors.
                from agno.knowledge.page._coordinator import _failure

                log_debug(f"Page expansion failed for {page.path}: {_failure(exc)}")
                page.unavailable = True
            else:
                page._complete(text, remaining)
        return evidence

    async def aexpand(self, result: PageSearchResult) -> PageEvidence:
        """Expand in rank order using the existing bounded asynchronous reads."""
        evidence = _group(result)
        for page, remaining, timeout in self._reads(evidence):
            try:
                read = self.knowledge.aread_full_page(
                    to_page_path(page.path), revision=page.revision, max_chars=remaining, timeout=timeout
                )
                # The worker deadline starts after setup. Bound cold setup too when a deadline was requested.
                text = await read if self.expansion_timeout is None else await asyncio.wait_for(read, timeout)
            except Exception as exc:
                from agno.knowledge.page._coordinator import _failure

                log_debug(f"Page expansion failed for {page.path}: {_failure(exc)}")
                page.unavailable = True
            else:
                page._complete(text, remaining)
        return evidence

    def _render(self, evidence: PageEvidence, run_context: Optional[RunContext], started: float) -> str:
        if self.max_tokens is None:
            text = self.renderer(evidence)
        else:
            evidence, text = _fit(evidence, self.renderer, self.max_tokens * 4)
        observation = _observation(run_context)
        if observation is not None and observation.evidence is None:
            observation.duration_ms = (time.perf_counter() - started) * 1000
            observation.evidence = evidence
            observation.rendered = text
        _record_revisions(run_context, ((page.path, page.revision) for page in evidence.pages))
        return text

    def __call__(self, run_input: Any, session: Any = None, run_context: Optional[RunContext] = None) -> str:
        started = time.perf_counter()
        query, alternatives = self._query(run_input, session, run_context)
        if not query:
            return ""
        try:
            result = self.search_result_format.format(_search_pages(self.knowledge, query, alternatives))
        except SearchUnavailable:
            evidence = PageEvidence(error=self.search_result_format.unavailable_message)
        else:
            evidence = self.expand(result)
        return self._render(evidence, run_context, started)

    async def __acall__(self, run_input: Any, session: Any = None, run_context: Optional[RunContext] = None) -> str:
        started = time.perf_counter()
        query, alternatives = self._query(run_input, session, run_context)
        if not query:
            return ""
        try:
            result = self.search_result_format.format(await _asearch_pages(self.knowledge, query, alternatives))
        except SearchUnavailable:
            evidence = PageEvidence(error=self.search_result_format.unavailable_message)
        else:
            evidence = await self.aexpand(result)
        return self._render(evidence, run_context, started)
