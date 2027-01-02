"""Compatibility imports for URL readers."""

from agno.knowledge.fetcher.base import FetchedPage, PageFetcher, RateLimited, RateLimitPolicy, rate_limit_from_text
from agno.knowledge.fetcher.httpx import HttpxPageFetcher, extract_page_text, extract_page_title
from agno.knowledge.fetcher.parallel import ParallelPageFetcher

__all__ = [
    "FetchedPage",
    "HttpxPageFetcher",
    "PageFetcher",
    "ParallelPageFetcher",
    "RateLimitPolicy",
    "RateLimited",
    "extract_page_text",
    "extract_page_title",
    "rate_limit_from_text",
]
