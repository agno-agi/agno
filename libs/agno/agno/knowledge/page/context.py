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


@dataclass
class _PageObservation:
    """Transient, private to one turn. Neither the evidence nor the rendered text goes into session metadata."""

    evidence: Optional[PageEvidence] = None
    rendered: Optional[str] = None
    duration_ms: Optional[float] = None
    revisions: dict[str, set[str]] = field(default_factory=dict)

    def record(self, path: str, revision: Optional[str]) -> None:
        if revision and (path in self.revisions or len(self.revisions) < 256):
            self.revisions.setdefault(path, set()).add(revision)


# A child task inherits the scope, but never the parent's observation.
_observations: ContextVar[Optional[dict[str, _PageObservation]]] = ContextVar("page_observations", default=None)


def _observation(run_context: Any) -> Optional[_PageObservation]:
    observations = _observations.get()
    if observations is None or not getattr(run_context, "run_id", None):
        return None
    return observations.setdefault(run_context.run_id, _PageObservation())


def _record_revisions(run_context: Any, revisions: Iterator[tuple[str, Optional[str]]]) -> None:
    """Keep only revision identifiers on the live output, even outside an evaluation scope."""
    output = run_context._reference_output() if hasattr(run_context, "_reference_output") else None
    observation = _observation(run_context)
    if output is None and observation is None:
        return
    # An empty mapping distinguishes observed but unversioned pages from an unpinned answer.
    live = vars(output).setdefault("_page_revisions", {}) if output is not None else None
    for path, revision in revisions:
        if observation is not None:
            observation.record(path, revision)
        if live is not None and revision and (path in live or len(live) < 256):
            live.setdefault(path, set()).add(revision)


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


def _fit(
    evidence: PageEvidence, renderer: Callable[[PageEvidence], str], budget: int, model_id: str
) -> tuple[PageEvidence, str]:
    """Fit the wrapped message, retaining the exact ranked search for evaluation."""
    from agno.run._context import _format_context
    from agno.utils.tokens import _count_with_encoding, _local_tiktoken_encoding

    encoding = _local_tiktoken_encoding(model_id)

    def remaining(text: str) -> int:
        wrapped = _format_context(text) or ""
        return budget - _count_with_encoding(wrapped, encoding)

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

    # Allow about 32 tokens for a new page's attribution in addition to a useful body.
    min_body_tokens = 48
    min_page_tokens = min_body_tokens + 32
    selected: list[Union[CompactHit, ConfidenceHit]] = []
    for hit in first + rest:
        if remaining(_group(result, [*selected, hit]).render()) >= 0:
            selected.append(hit)
            continue

        # Shorten only the last body. Leave titles, citations and delimiters intact.
        content = hit["content"]
        tokens = encoding.encode_ordinary(content) if encoding else content
        low, high = 0, len(tokens)
        partial = hit.copy()
        best = ""
        while high - low > 1:
            mid = (low + high) // 2
            prefix = encoding.decode(tokens[:mid], errors="ignore") if encoding else content[:mid]
            partial["content"] = prefix + " …"
            if remaining(_group(result, [*selected, partial]).render()) >= 0:
                low, best = mid, partial["content"]
            else:
                high = mid
        # Avoid tiny fragments. Try a shorter citation if there is space for another section.
        if low >= (min_body_tokens if encoding else min_body_tokens * 4):
            partial["content"] = best
            selected.append(partial)
            break
        if selected and remaining(_group(result, selected).render()) < min_page_tokens:
            break

    packed = _group(result, selected)
    # Opt-in reads may replace an excerpt only if the other selected pages still fit.
    upgrades = {(p.path, p.revision): p for p in evidence.pages if p.coverage == "full" or p.unavailable}
    for page in packed.pages:
        upgrade = upgrades.get((page.path, page.revision))
        if upgrade:
            original = page.body
            if upgrade.unavailable:
                page.unavailable = True
            else:
                page.body, page.coverage = upgrade.body, "full"
            if remaining(packed.render()) < 0:
                page.body, page.coverage, page.unavailable = original, "excerpts", False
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

    def _render(self, evidence: PageEvidence, run_context: Optional[RunContext], started: float, agent: Any) -> str:
        if self.max_tokens is None:
            text = self.renderer(evidence)
        else:
            model_id = getattr(getattr(agent, "model", None), "id", None) or ""
            evidence, text = _fit(evidence, self.renderer, self.max_tokens, model_id)
        observation = _observation(run_context)
        if observation is not None and observation.evidence is None:
            observation.duration_ms = (time.perf_counter() - started) * 1000
            observation.evidence = evidence
            observation.rendered = text
        _record_revisions(run_context, ((page.path, page.revision) for page in evidence.pages))
        return text

    def __call__(
        self, run_input: Any, session: Any = None, run_context: Optional[RunContext] = None, agent: Any = None
    ) -> str:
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
        return self._render(evidence, run_context, started, agent)

    async def __acall__(
        self, run_input: Any, session: Any = None, run_context: Optional[RunContext] = None, agent: Any = None
    ) -> str:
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
        return self._render(evidence, run_context, started, agent)
