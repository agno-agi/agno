"""Parallel extraction with per-page HTTP fallback."""

import asyncio
import time
from importlib.util import find_spec
from os import getenv
from typing import TYPE_CHECKING, Dict, List, Optional, Set

from agno.knowledge.fetcher.base import FetchedPage, PageFetcher, RateLimited, RateLimitPolicy
from agno.knowledge.fetcher.httpx import HttpxPageFetcher, _failure_reason
from agno.knowledge.reader.utils.url_validation import (
    is_host_allowed,
)
from agno.utils.log import log_debug, log_info

if TYPE_CHECKING:
    from agno.context.backend import ContextBackend


_DEFAULT_MAX_CHARS = 50_000


class ParallelPageFetcher:
    """Parallel's extraction API with the built-in fetcher as the per-page fallback.

    ``allowed_hosts`` is enforced on the submitted URL; the provider fetches on its own
    infrastructure and may follow a site's redirects, which this client cannot observe or
    veto (unlike the built-in fetcher, whose redirect guard blocks off-host hops). A page
    behind an off-host redirect comes back labeled with the submitted URL. Use
    ``HttpxPageFetcher`` when redirect-boundary enforcement matters more than extraction
    quality.

    The backend is resolved once, at construction, silently: the keyed SDK when
    ``PARALLEL_API_KEY`` (or ``api_key``) is set and ``parallel`` is importable, else the
    keyless MCP endpoint when ``mcp`` is importable, else this fetcher *is* the built-in
    fetcher. Provider rate limits are retried per ``RateLimitPolicy`` (a retrying task keeps
    its concurrency slot, which throttles the whole read while the provider is limiting);
    after ``breaker_after`` consecutive rate-limited requests the rest of the read goes to
    the fallback, reported once and recorded per page in ``attempts``.
    """

    def __init__(
        self,
        *,
        backend: Optional["ContextBackend"] = None,
        api_key: Optional[str] = None,
        concurrency: int = 8,
        batch_size: int = 10,
        max_chars: int = _DEFAULT_MAX_CHARS,
        policy: Optional[RateLimitPolicy] = None,
        fallback: Optional[PageFetcher] = None,
    ):
        self.concurrency = concurrency
        self.max_chars = max_chars
        self.policy = policy if policy is not None else RateLimitPolicy()
        self.fallback: PageFetcher = fallback if fallback is not None else HttpxPageFetcher(concurrency=concurrency)
        self.backend = backend if backend is not None else self._resolve_backend(api_key)
        limit = getattr(self.backend, "fetch_batch_limit", 1) if self.backend is not None else 1
        self.batch_size = max(1, min(batch_size, limit))

    @staticmethod
    def _resolve_backend(api_key: Optional[str]) -> Optional["ContextBackend"]:
        # Imported lazily: a knowledge import must not load the context package until a
        # provider-backed fetcher is actually constructed.
        key = api_key if api_key is not None else (getenv("PARALLEL_API_KEY", "") or None)
        if key and find_spec("parallel") is not None:
            from agno.context.web.parallel import ParallelBackend

            return ParallelBackend(api_key=key)
        if find_spec("mcp") is not None:
            from agno.context.web.parallel_mcp import ParallelMCPBackend

            return ParallelMCPBackend(api_key=key)
        return None

    @property
    def extractor_id(self) -> str:
        if self.backend is None:
            return getattr(self.fallback, "extractor_id", "httpx")
        return getattr(self.backend, "extractor_id", "parallel")

    # --- async ---

    async def afetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]:
        if self.backend is None:
            return await self.fallback.afetch_many(urls, allowed_hosts=allowed_hosts)

        results: Dict[str, FetchedPage] = {}
        fetchable: List[str] = []
        seen: Set[str] = set()
        for url in urls:
            if url in seen:
                continue
            seen.add(url)
            if not is_host_allowed(url, allowed_hosts):
                results[url] = FetchedPage(url=url, error="off-host", extractor=self.extractor_id)
            else:
                fetchable.append(url)

        semaphore = asyncio.Semaphore(self.concurrency)
        # Per-call state on purpose — the fetcher instance is shared across concurrent reads.
        state = {"consecutive_rate_limits": 0, "tripped": False}

        async def fetch_batch(batch: List[str]) -> List[FetchedPage]:
            async with semaphore:
                attempts: List[Dict[str, str]] = []
                for attempt in range(self.policy.max_retries + 1):
                    if state["tripped"]:
                        break
                    try:
                        pages = await self.backend.afetch_many(batch, max_chars=self.max_chars)  # type: ignore[union-attr]
                        state["consecutive_rate_limits"] = 0
                        for page in pages:
                            page.attempts = attempts + [{"extractor": page.extractor, "outcome": page.error or "ok"}]
                        return pages
                    except RateLimited as e:
                        attempts.append({"extractor": self.extractor_id, "outcome": "rate-limited"})
                        state["consecutive_rate_limits"] += 1
                        if state["consecutive_rate_limits"] >= self.policy.breaker_after:
                            if not state["tripped"]:
                                state["tripped"] = True
                                log_info(
                                    f"{self.extractor_id} rate-limited "
                                    f"{state['consecutive_rate_limits']} times in a row; "
                                    "fetching the rest of this read with the built-in fetcher"
                                )
                            break
                        if attempt < self.policy.max_retries:
                            await asyncio.sleep(self._delay(e, attempt))
                    except Exception as e:
                        attempts.append({"extractor": self.extractor_id, "outcome": _failure_reason(e)})
                        log_debug(f"{self.extractor_id} fetch failed for batch of {len(batch)}: {e}")
                        break
            # Provider unavailable for this batch: the fallback owns these pages now.
            pages = await self.fallback.afetch_many(batch, allowed_hosts=allowed_hosts)
            for page in pages:
                page.attempts = attempts + page.attempts
            return pages

        batches = [fetchable[i : i + self.batch_size] for i in range(0, len(fetchable), self.batch_size)]
        fallback_extractor = getattr(self.fallback, "extractor_id", "httpx")
        for batch_pages in await asyncio.gather(*[fetch_batch(batch) for batch in batches]):
            # Pages the fallback already produced have nowhere further to fall
            retry_urls = [page.url for page in batch_pages if not page.ok and page.extractor != fallback_extractor]
            retry_pages: Dict[str, FetchedPage] = {}
            if retry_urls:
                # Pages the provider could not serve fall through to the fallback one level.
                for fallback_page in await self.fallback.afetch_many(retry_urls, allowed_hosts=allowed_hosts):
                    retry_pages[fallback_page.url] = fallback_page
            for page in batch_pages:
                replacement = retry_pages.get(page.url)
                if replacement is not None:
                    replacement.attempts = page.attempts + replacement.attempts
                    results[page.url] = replacement
                else:
                    results[page.url] = page

        return [results.get(url, FetchedPage(url=url, error="not fetched")) for url in urls]

    # --- sync ---

    def fetch_many(self, urls: List[str], *, allowed_hosts: Optional[List[str]] = None) -> List[FetchedPage]:
        if self.backend is None:
            return self.fallback.fetch_many(urls, allowed_hosts=allowed_hosts)

        results: Dict[str, FetchedPage] = {}
        fetchable: List[str] = []
        seen: Set[str] = set()
        for url in urls:
            if url in seen:
                continue
            seen.add(url)
            if not is_host_allowed(url, allowed_hosts):
                results[url] = FetchedPage(url=url, error="off-host", extractor=self.extractor_id)
            else:
                fetchable.append(url)

        consecutive_rate_limits = 0
        tripped = False
        for start in range(0, len(fetchable), self.batch_size):
            batch = fetchable[start : start + self.batch_size]
            attempts: List[Dict[str, str]] = []
            batch_pages: Optional[List[FetchedPage]] = None
            if not tripped:
                for attempt in range(self.policy.max_retries + 1):
                    try:
                        batch_pages = self.backend.fetch_many(batch, max_chars=self.max_chars)
                        consecutive_rate_limits = 0
                        for page in batch_pages:
                            page.attempts = attempts + [{"extractor": page.extractor, "outcome": page.error or "ok"}]
                        break
                    except RateLimited as e:
                        attempts.append({"extractor": self.extractor_id, "outcome": "rate-limited"})
                        consecutive_rate_limits += 1
                        if consecutive_rate_limits >= self.policy.breaker_after:
                            tripped = True
                            log_info(
                                f"{self.extractor_id} rate-limited {consecutive_rate_limits} times in a row; "
                                "fetching the rest of this read with the built-in fetcher"
                            )
                            break
                        if attempt < self.policy.max_retries:
                            time.sleep(self._delay(e, attempt))
                    except Exception as e:
                        attempts.append({"extractor": self.extractor_id, "outcome": _failure_reason(e)})
                        log_debug(f"{self.extractor_id} fetch failed for batch of {len(batch)}: {e}")
                        break
            if batch_pages is None:
                batch_pages = self.fallback.fetch_many(batch, allowed_hosts=allowed_hosts)
                for page in batch_pages:
                    page.attempts = attempts + page.attempts

            fallback_extractor = getattr(self.fallback, "extractor_id", "httpx")
            # Pages the fallback already produced have nowhere further to fall
            retry_urls = [page.url for page in batch_pages if not page.ok and page.extractor != fallback_extractor]
            retry_pages: Dict[str, FetchedPage] = {}
            if retry_urls:
                for fallback_page in self.fallback.fetch_many(retry_urls, allowed_hosts=allowed_hosts):
                    retry_pages[fallback_page.url] = fallback_page
            for page in batch_pages:
                replacement = retry_pages.get(page.url)
                if replacement is not None:
                    replacement.attempts = page.attempts + replacement.attempts
                    results[page.url] = replacement
                else:
                    results[page.url] = page

        return [results.get(url, FetchedPage(url=url, error="not fetched")) for url in urls]

    def _delay(self, exc: RateLimited, attempt: int) -> float:
        if self.policy.honor_retry_after and exc.retry_after is not None:
            return min(max(exc.retry_after, 0.0), self.policy.max_delay)
        return min(self.policy.base_delay * (2**attempt), self.policy.max_delay)
