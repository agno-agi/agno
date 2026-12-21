"""Read-only polling shared by AgentOS health checks and run lookups."""

import asyncio
import math
import time
from typing import Awaitable, Callable, Optional, TypeVar

from httpx import HTTPStatusError, NetworkError, RemoteProtocolError, TimeoutException

from agno.exceptions import RemoteServerUnavailableError

_T = TypeVar("_T")


def validate_wait(timeout: Optional[float], poll_interval: float) -> None:
    for name, value in (("timeout", timeout), ("poll_interval", poll_interval)):
        if value is None and name == "timeout":
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be a positive finite number of seconds")


def _retryable(error: Exception, timeout: Optional[float], failures: int) -> bool:
    # An unbounded wait is for a running job, not a permanently unreachable service.
    if timeout is None and failures > 3:
        return False
    if isinstance(error, HTTPStatusError):
        return error.response.status_code in (408, 429, 500, 502, 503, 504)
    return isinstance(error, (RemoteServerUnavailableError, NetworkError, RemoteProtocolError, TimeoutException))


async def poll(
    read: Callable[[], Awaitable[Optional[_T]]],
    timeout: Optional[float],
    poll_interval: float,
    timeout_error: TimeoutError,
) -> _T:
    """Only GETs may be retried. None means the result isn't ready yet."""
    validate_wait(timeout, poll_interval)

    async def wait() -> _T:
        failures = 0
        while True:
            try:
                result = await read()
                failures = 0
                if result is not None:
                    return result
            except Exception as exc:
                failures += 1
                if not _retryable(exc, timeout, failures):
                    raise
            await asyncio.sleep(poll_interval)

    try:
        # One event-loop (monotonic) deadline covers in-flight requests and sleeps.
        return await asyncio.wait_for(wait(), timeout)
    except asyncio.TimeoutError as exc:
        raise timeout_error from exc


def poll_sync(
    read: Callable[[Optional[float]], Optional[_T]],
    timeout: Optional[float],
    poll_interval: float,
    timeout_error: TimeoutError,
) -> _T:
    """Bound blocking HTTP timeouts and sleeps by the remaining wait budget."""
    validate_wait(timeout, poll_interval)
    failures = 0
    deadline = time.monotonic() + timeout if timeout is not None else None
    while True:
        remaining = deadline - time.monotonic() if deadline is not None else None
        if remaining is not None and remaining <= 0:
            raise timeout_error
        try:
            result = read(remaining)
            failures = 0
            if deadline is not None and time.monotonic() >= deadline:
                raise timeout_error
            if result is not None:
                return result
        except Exception as exc:
            failures += 1
            if not _retryable(exc, timeout, failures):
                raise
        time.sleep(poll_interval if deadline is None else max(0, min(poll_interval, deadline - time.monotonic())))
