"""Server-owned run origin. Never take public admission from input or metadata."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Optional, Tuple

_PUBLIC_TARGET = "_agno_public_target"
_public_target: ContextVar[Optional[Tuple[str, str]]] = ContextVar("public_run_target", default=None)


@contextmanager
def _admission(target: Optional[Tuple[str, str]]) -> Iterator[None]:
    token = _public_target.set(target)
    try:
        yield
    finally:
        _public_target.reset(token)


def _origin(kind: str, component_id: Optional[str]) -> Optional[str]:
    return "public" if component_id and _public_target.get() == (kind, component_id) else None
