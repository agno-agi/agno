"""Compact, JSON-ready views over the existing ranked page search."""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING, Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing_extensions import TypedDict

from agno.knowledge.page.types import SearchHit, SearchResult, SearchUnavailable
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge


def to_page_path(site_path: str) -> str:
    """Convert a site-relative path to storage. A public /foo.md names /foo.md.md."""
    from urllib.parse import unquote

    from agno.knowledge.page._source import page_path

    if not isinstance(site_path, str) or not site_path.startswith("/") or "//" in site_path:
        raise ValueError("invalid_page_path")
    if site_path == "/":
        return "/index.md"
    path = site_path.removesuffix("/")
    if unquote(path.rsplit("/", 1)[-1]) in (".", ".."):
        raise ValueError("invalid_page_path")
    return page_path(path + ".md")


def to_site_path(storage_path: str) -> str:
    """Return the decoded site path, removing exactly one Markdown suffix."""
    from agno.knowledge.page._source import page_path

    if not isinstance(storage_path, str) or not storage_path.endswith(".md"):
        raise ValueError("invalid_page_path")
    path = page_path(storage_path)
    if path == "/index.md":
        return "/"
    site_path = path[:-3]
    # A suffix-only filename would alias another page, and removing the suffix
    # from "..md" or "...md" would introduce a traversal segment.
    if site_path.rsplit("/", 1)[-1] in ("", ".", ".."):
        raise ValueError("invalid_page_path")
    return site_path


def _normalize(text: str) -> str:
    return " ".join(text.split())[:500].rstrip() if isinstance(text, str) else ""


def prepare_page_query(query: str, alternatives: Optional[list[str]] = None) -> tuple[str, Optional[list[str]]]:
    """Normalize free text before calling the strict page APIs."""
    primary = _normalize(query)
    if not primary:
        raise ValueError("invalid_search_query")
    if alternatives is not None and not isinstance(alternatives, list):
        raise ValueError("invalid_search_alternatives")
    seen = {primary.casefold()}
    distinct = []
    for phrase in alternatives or []:
        text = _normalize(phrase)
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            distinct.append(text)
            if len(distinct) == 3:
                break
    return primary, distinct or None


def _search_pages(knowledge: Knowledge, query: str, alternatives: Optional[list[str]]) -> SearchResult:
    """Retrieve with the full rich-result budget before applying the output format."""
    query, alternatives = prepare_page_query(query, alternatives)
    try:
        return knowledge.search_pages(query, alternatives=alternatives, max_output_bytes=32_000)
    except Exception as exc:
        # Storage is loaded by the failed search, not at import time.
        from agno.knowledge.page._coordinator import _failure

        log_warning(f"Page search failed: {_failure(exc)}")
        if isinstance(exc, SearchUnavailable):
            raise
        raise SearchUnavailable() from exc


async def _asearch_pages(knowledge: Knowledge, query: str, alternatives: Optional[list[str]]) -> SearchResult:
    query, alternatives = prepare_page_query(query, alternatives)
    try:
        return await knowledge.asearch_pages(query, alternatives=alternatives, max_output_bytes=32_000)
    except Exception as exc:
        # Storage is loaded by the failed search, not at import time.
        from agno.knowledge.page._coordinator import _failure

        log_warning(f"Page search failed: {_failure(exc)}")
        if isinstance(exc, SearchUnavailable):
            raise
        raise SearchUnavailable() from exc


class _Section(TypedDict):
    path: str
    url: str
    title: str
    content: str
    revision: str


class CompactHit(_Section):
    score: float


class ConfidenceHit(_Section):
    confidence: Annotated[float, Field(description="Retrieval relevance score, not an answer probability.")]


class _Completeness(TypedDict, total=False):
    partial: bool
    truncated: bool
    omitted_count: int
    warnings: list[str]


class CompactResult(_Completeness):
    results: list[CompactHit]


class ConfidenceResult(_Completeness):
    results: list[ConfidenceHit]


PageSearchResult = Union[CompactResult, ConfidenceResult]


class SearchResultFormat(BaseModel):
    """Format ranked page sections for search tools and automatic context.

    Args:
        score_field: Name the relevance score "score" or "confidence".
        score_precision: Decimal places to keep, or None for full precision.
        max_output_bytes: UTF-8 byte limit for the JSON result. Lower-ranked sections
            are removed whole until it fits.
        ensure_ascii: Escape non-ASCII characters in the JSON text.
        strip_trailing_slash: Remove trailing slashes from citation URLs.
        unavailable_message: Message to show when search is unavailable.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    score_field: Literal["score", "confidence"] = "score"
    score_precision: Optional[int] = Field(default=None, ge=0, le=15)
    max_output_bytes: int = Field(default=24_000, ge=128, le=32_000)
    ensure_ascii: bool = True
    strip_trailing_slash: bool = False
    unavailable_message: str = "search_unavailable"

    @classmethod
    def _resolve(
        cls, override: Optional[SearchResultFormat], default: Optional[SearchResultFormat] = None
    ) -> Optional[SearchResultFormat]:
        """Keep None for callers that return rich page results by default."""
        value = default if override is None else override
        if value is not None and not isinstance(value, cls):
            raise ValueError("search_result_format must be a SearchResultFormat")
        return value

    def _error_json(self, message: str) -> str:
        return json.dumps({"error": message, "results": []}, ensure_ascii=self.ensure_ascii)

    @model_validator(mode="after")
    def _check_failure_message(self) -> SearchResultFormat:
        error = self._error_json(self.unavailable_message)
        if not self.unavailable_message.strip() or len(error.encode("utf-8")) > self.max_output_bytes:
            raise ValueError("unavailable_message must be nonempty and fit the JSON budget")
        return self

    def dumps(self, result: PageSearchResult) -> str:
        """Serialize using the exact encoding used to select the ranked prefix."""
        return json.dumps(result, ensure_ascii=self.ensure_ascii, allow_nan=False)

    def format(self, result: SearchResult) -> PageSearchResult:
        """Preserve upstream omissions and drop only whole sections, lowest rank first."""
        return self._project(result)[0]

    def _project(self, result: SearchResult) -> tuple[PageSearchResult, list[SearchHit], str]:
        from agno.fs.errors import InvalidPathError

        retained: list[SearchHit] = []
        sections: list[_Section] = []
        scores: list[float] = []
        for hit in result.results:
            if not math.isfinite(hit.score):
                continue
            try:
                path = to_site_path(hit.path)
            except (ValueError, InvalidPathError):
                continue
            retained.append(hit)
            sections.append(
                _Section(
                    path=path,
                    url=hit.url.rstrip("/") if self.strip_trailing_slash else hit.url,
                    title=hit.title,
                    content=hit.content,
                    revision=hit.revision,
                )
            )
            scores.append(hit.score if self.score_precision is None else round(hit.score, self.score_precision))
        payload: PageSearchResult
        if self.score_field == "confidence":
            payload = ConfidenceResult(results=[ConfidenceHit(**s, confidence=v) for s, v in zip(sections, scores)])
        else:
            payload = CompactResult(results=[CompactHit(**s, score=v) for s, v in zip(sections, scores)])
        if result.truncated or result.omitted_count:
            payload["truncated"] = result.truncated
            payload["omitted_count"] = result.omitted_count
        if result.partial:
            payload["partial"] = True
        if result.warnings:
            payload["warnings"] = list(result.warnings)
        invalid = len(result.results) - len(retained)
        if invalid:
            payload["partial"] = True
            payload["warnings"] = [*result.warnings, "invalid_hit"]
            payload["omitted_count"] = result.omitted_count + invalid
        while True:
            text = self.dumps(payload)
            if len(text.encode("utf-8")) <= self.max_output_bytes:
                return payload, retained, text
            if not retained:
                raise SearchUnavailable()
            retained.pop()
            payload["results"].pop()
            payload["truncated"] = True
            payload["omitted_count"] = payload.get("omitted_count", 0) + 1
