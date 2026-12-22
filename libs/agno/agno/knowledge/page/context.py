"""Per-turn evidence from the published page index."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from html import escape
from typing import TYPE_CHECKING, Any, Callable, Iterator, Literal, Optional, Union

from agno.knowledge.page.search import CompactPageSearch, PageSearchResult, _normalize, to_page_path
from agno.knowledge.page.types import SearchUnavailable

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.page.search import CompactHit, ConfidenceHit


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
        if self.search.get("truncated") or self.search.get("omitted_count"):
            blocks.append(
                f"Search results are truncated. {self.search.get('omitted_count', 0)} ranked result(s) omitted."
            )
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


def _group(result: PageSearchResult) -> PageEvidence:
    groups: dict[tuple[str, Optional[str]], list[Union[CompactHit, ConfidenceHit]]] = {}
    for hit in result["results"]:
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


def _text(content: Any) -> str:
    """Extract only explicit user text. Never stringify files, images or arbitrary inputs."""
    from agno.models.message import Message

    if isinstance(content, list) and content and isinstance(content[-1], (Message, dict)):
        last = content[-1]
        if isinstance(last, Message) or "role" in last:
            content = last
    if isinstance(content, Message):
        if content.role != "user" or not content.add_to_agent_memory or content.from_history:
            return ""
        content = content.content
    elif isinstance(content, dict):
        if content.get("role") != "user":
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


@dataclass(frozen=True)
class PageContext:
    """Stateless Agent and Team provider. expand/aexpand also accept a saved compact result."""

    knowledge: Knowledge
    page_output: CompactPageSearch
    include_previous_query: bool
    expand_pages: bool
    max_page_chars: int
    expansion_timeout: Optional[float]
    renderer: Callable[[PageEvidence], str]

    def _query(self, run_input: Any, session: Any) -> tuple[str, Optional[list[str]]]:
        current = _text(getattr(run_input, "input_content", None))
        if current and self.include_previous_query and session is not None:
            for message in reversed(session.get_messages(skip_roles=["assistant", "system", "tool"])):
                previous = _text(message)
                if previous and not previous.lower().startswith("<context>"):
                    if previous.casefold() != current.casefold():
                        return current, [previous, f"{previous} {current}"]
                    break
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
                text = self.knowledge.read_full_page(
                    to_page_path(page.path), revision=page.revision, max_chars=remaining, timeout=timeout
                )
            except Exception:
                # A failed optional read must not discard other pages or expose storage errors.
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
            except Exception:
                page.unavailable = True
            else:
                page._complete(text, remaining)
        return evidence

    def __call__(self, run_input: Any, session: Any = None) -> str:
        query, alternatives = self._query(run_input, session)
        if not query:
            return ""
        try:
            result = self.page_output.run(self.knowledge, query, alternatives=alternatives)
        except SearchUnavailable:
            return self.renderer(PageEvidence(error=self.page_output.unavailable_message))
        return self.renderer(self.expand(result))

    async def __acall__(self, run_input: Any, session: Any = None) -> str:
        query, alternatives = self._query(run_input, session)
        if not query:
            return ""
        try:
            result = await self.page_output.arun(self.knowledge, query, alternatives=alternatives)
        except SearchUnavailable:
            return self.renderer(PageEvidence(error=self.page_output.unavailable_message))
        return self.renderer(await self.aexpand(result))
