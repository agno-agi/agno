"""Identify the schedule that dispatched the current work, independently of its permissions."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Callable, Iterator, Optional

SCHEDULE_ID_KEY = "_agno_schedule_id"

_dispatch: ContextVar[Optional[Callable[[], Optional[str]]]] = ContextVar("agno_schedule_dispatch", default=None)


def current_schedule_id() -> Optional[str]:
    dispatch = _dispatch.get()
    return dispatch() if dispatch is not None else None


@contextmanager
def schedule_dispatch(dispatch: Callable[[], Optional[str]]) -> Iterator[None]:
    token = _dispatch.set(dispatch)
    try:
        yield
    finally:
        _dispatch.reset(token)
