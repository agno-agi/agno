"""Shared page extraction results and provider contract."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Protocol, runtime_checkable

_TEXT_CONTENT_TYPES = ("text/plain", "text/markdown")


@dataclass
class FetchedPage:
    """One page's fetch result: the whole page as text, unchunked, with provenance."""

    url: str
    content: Optional[str] = None
    title: Optional[str] = None
    extractor: str = "httpx"
    error: Optional[str] = None
    attempts: List[Dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.content)


class RateLimited(Exception):
    """A provider said to slow down. ``retry_after`` is seconds when the provider named one."""

    def __init__(self, message: str, retry_after: Optional[float] = None):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass
class RateLimitPolicy:
    """How a provider-backed fetcher behaves when the provider rate-limits.

    A rate-limited request sleeps (``retry_after`` when the provider sent one, else exponential
    from ``base_delay`` capped at ``max_delay``) and retries up to ``max_retries`` times before
    that batch falls through to the fallback fetcher. After ``breaker_after`` consecutive
    rate-limited requests the provider is skipped for the remainder of the read.
    """

    max_retries: int = 3
    honor_retry_after: bool = True
    base_delay: float = 1.0
    max_delay: float = 30.0
    breaker_after: int = 5


@runtime_checkable
class PageFetcher(Protocol):
    """Turns page URLs into ``FetchedPage`` results, in input order, never raising per page."""

    def fetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]: ...

    async def afetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]: ...


def rate_limit_from_text(message: str) -> bool:
    """Whether a provider error message names a rate limit."""
    lowered = message.lower()
    return "rate limit" in lowered or "429" in lowered
