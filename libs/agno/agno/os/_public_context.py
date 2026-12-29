"""Request lifetime shared by public admission and AgentOS request boundaries."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from agno.os.public._limits import PublicLimiter


class NotPublicRequestError(RuntimeError):
    """The caller was never admitted through a PublicSurface, so it has no public quota.

    An admitted request that has ended raises a plain RuntimeError instead.
    """


@dataclass
class _PublicRequest:
    # Tasks and worker threads copy ContextVars but share this object. Clearing
    # the limiter also revokes copies that outlive the response.
    limiter: Optional[PublicLimiter]
    deadline: float


_public_request: ContextVar[Optional[_PublicRequest]] = ContextVar("agno_public_request", default=None)


def _request_limiter() -> PublicLimiter:
    request = _public_request.get()
    if request is None:
        raise NotPublicRequestError(
            "Public rate limit helpers require an active PublicSurface request. This caller was not admitted as public."
        )
    limiter = request.limiter
    if limiter is None or monotonic() >= request.deadline:
        raise RuntimeError("Public rate limit helpers require an active PublicSurface request. This one has ended.")
    return limiter
