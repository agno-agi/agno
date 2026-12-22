"""Polling for AgentOS health checks and run lookups. Only GETs may be retried."""

import asyncio
import math
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Awaitable, Callable, Optional, TypeVar

from anyio import move_on_after
from httpx import HTTPError, HTTPStatusError, NetworkError, RemoteProtocolError, TimeoutException

from agno.exceptions import RemoteServerUnavailableError

_T = TypeVar("_T")
_READERS = ThreadPoolExecutor(thread_name_prefix="agno-poll")


@dataclass(frozen=True)
class Wait:
    """Pass as background=Wait(...) to poll a submitted run until it stops or pauses.

    timeout is the overall polling budget in seconds (None waits indefinitely).
    poll_interval is the delay in seconds between consecutive reads.
    """

    timeout: Optional[float] = None
    poll_interval: float = 2.0

    def __post_init__(self) -> None:
        for name, value in (("timeout", self.timeout), ("poll_interval", self.poll_interval)):
            if name == "timeout" and value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite number of seconds")


def _retry_delay(error: Exception, interval: float) -> Optional[float]:
    if isinstance(error, HTTPStatusError):
        response = error.response
        if response.status_code not in (408, 429, 500, 502, 503, 504):
            return None
        # Public AgentOS uses 503 for responses that cannot be delivered even on retry.
        if response.status_code == 503:
            try:
                body = response.json()
            except ValueError:
                body = None
            detail = body.get("error") if isinstance(body, dict) else None
            if isinstance(detail, dict) and detail.get("code") in (
                "output_limit",
                "invalid_response_encoding",
                "unsupported_response_encoding",
                "run_failed",
            ):
                return None
        after = response.headers.get("retry-after", "").strip()
        if after:
            try:
                seconds = float(after) if after.isdigit() else parsedate_to_datetime(after).timestamp() - time.time()
                if math.isfinite(seconds):
                    return max(interval, seconds)
            except (TypeError, ValueError, OverflowError, OSError):
                pass
        return interval

    if isinstance(error, RemoteServerUnavailableError) and error.original_error is not None:
        error = error.original_error
    if isinstance(error, (NetworkError, RemoteProtocolError, TimeoutException)):
        cause: Optional[BaseException] = error
        seen = set()
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            if isinstance(cause, ssl.SSLCertVerificationError):
                return None
            cause = cause.__cause__ or cause.__context__
        return interval
    return None


async def poll(
    read: Callable[[], Awaitable[_T]],
    ready: Callable[[_T], bool],
    wait: Wait,
    timeout_error: TimeoutError,
    *,
    max_retries: Optional[int] = None,
) -> _T:
    failures = 0
    last_error: Optional[Exception] = None
    # A cancellation scope bounds both reads and sleeps without catching a TimeoutError
    # raised by the transport itself. None leaves the caller's deadline alone.
    with move_on_after(wait.timeout):
        while True:
            delay = wait.poll_interval
            try:
                result = await read()
            except (HTTPError, RemoteServerUnavailableError) as exc:
                failures += 1
                last_error = exc
                retry = _retry_delay(exc, delay)
                if retry is None or (max_retries is not None and failures > max_retries):
                    raise
                delay = retry
            else:
                if ready(result):
                    return result
                failures = 0
                last_error = None
            await asyncio.sleep(delay)
    raise timeout_error from last_error


def poll_sync(
    read: Callable[[Optional[float]], _T],
    ready: Callable[[_T], bool],
    wait: Wait,
    timeout_error: TimeoutError,
    *,
    max_retries: Optional[int] = None,
) -> _T:
    """Keep the configured sync transport, including its auth, proxies and connection pool."""
    from agno.agents.base import run_coroutine_sync

    deadline = time.monotonic() + wait.timeout if wait.timeout is not None else None

    async def get() -> _T:
        if deadline is None:
            return read(None)
        # HTTPX timeouts only bound inactivity between chunks. Keep a slow read
        # off the polling loop so the caller can return at the overall deadline.
        return await asyncio.get_running_loop().run_in_executor(_READERS, copy_context().run, read, deadline)

    return run_coroutine_sync(poll(get, ready, wait, timeout_error, max_retries=max_retries))
