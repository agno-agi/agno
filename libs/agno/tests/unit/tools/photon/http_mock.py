"""An in-process HTTP router for the Photon tests, following Agno's ``httpx.MockTransport`` convention.

Like ``tests/unit/reader/test_page_fetcher.py``, ``mock_httpx`` hangs one ``httpx.MockTransport`` on every
client the code under test builds, by monkeypatching the ``httpx.Client`` and ``httpx.AsyncClient``
constructors. It also replaces ``httpx.stream``, whose own client the constructor patch cannot reach, because the
sync attachment download uses it.

Each route matches by method and URL, answers with a preset response, a sequence, or a handler, and records its
calls. A request no route matches fails the test.
"""

import json
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Union

import httpx
import pytest

Handler = Callable[[httpx.Request], httpx.Response]
"""Builds the response for a request, or raises to fail it as a transport would."""
SideEffect = Union[Handler, Sequence[Union[httpx.Response, Exception]]]
"""A handler, or responses and exceptions served one per call, in order."""
Outcome = Union[httpx.Response, Handler, deque[Union[httpx.Response, Exception]]]
"""What a route answers with: one response for every call, a handler, or a queue served in order."""


@dataclass(frozen=True)
class Call:
    """One request a route or the router received."""

    request: httpx.Request


class Calls(list[Call]):
    """The calls received so far, oldest first."""

    @property
    def last(self) -> Call:
        return self[-1]


def _contains(actual: Any, expected: Any) -> bool:
    """Whether ``actual`` holds ``expected``: mappings may carry more keys, everything else must be equal."""
    if isinstance(expected, Mapping):
        return isinstance(actual, Mapping) and all(
            key in actual and _contains(actual[key], value) for key, value in expected.items()
        )
    return actual == expected


@dataclass(frozen=True)
class _Pattern:
    """What a request must match. A URL without a port or query matches any port or query."""

    method: str | None
    url: httpx.URL | None
    host: str | None
    json_contains: Mapping[str, Any] | None

    def matches(self, request: httpx.Request) -> bool:
        target = request.url
        if self.method is not None and request.method != self.method.upper():
            return False
        if self.host is not None and target.host != self.host:
            return False
        if self.url is not None and (
            (target.scheme, target.host, target.path) != (self.url.scheme, self.url.host, self.url.path)
            or (self.url.port is not None and target.port != self.url.port)
            or (bool(self.url.params) and target.params != self.url.params)
        ):
            return False
        if self.json_contains is not None:
            try:
                body = json.loads(request.content)
            except ValueError:
                return False
            return _contains(body, self.json_contains)
        return True


class Route:
    """Answers the requests its pattern matches. Without ``respond`` or ``mock`` it answers 200 with no body."""

    def __init__(self, pattern: _Pattern) -> None:
        self._pattern = pattern
        self._outcome: Outcome = httpx.Response(200)
        self.calls = Calls()

    @property
    def called(self) -> bool:
        return bool(self.calls)

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def respond(
        self,
        status_code: int = 200,
        *,
        json: Any = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> "Route":
        """Answer every call with this response."""
        return self.mock(return_value=httpx.Response(status_code, json=json, content=content, headers=headers))

    def mock(self, return_value: httpx.Response | None = None, side_effect: SideEffect | None = None) -> "Route":
        """Answer every call with ``return_value``, or each call through ``side_effect``. Give exactly one."""
        if (return_value is None) == (side_effect is None):
            raise ValueError("Give exactly one of return_value and side_effect.")
        if return_value is not None:
            self._outcome = return_value
        elif callable(side_effect):
            self._outcome = side_effect
        else:
            self._outcome = deque(side_effect or ())
        return self

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(request))
        outcome = self._outcome
        if isinstance(outcome, httpx.Response):
            response = outcome
        elif isinstance(outcome, deque):
            if not outcome:
                raise AssertionError(f"No responses left for {request.method} {request.url}")
            next_outcome = outcome.popleft()
            if isinstance(next_outcome, Exception):
                raise next_outcome
            response = next_outcome
        else:
            response = outcome(request)
        # A fresh response per call, so a preset one can answer many requests.
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=response.stream,
            request=request,
            extensions=dict(response.extensions),
        )


class MockRouter:
    """Routes every request to the first route registered for it and records all of them in ``calls``."""

    def __init__(self) -> None:
        self._routes: list[Route] = []
        self.calls = Calls()

    def route(
        self,
        method: str | None = None,
        url: str | None = None,
        *,
        host: str | None = None,
        json_contains: Mapping[str, Any] | None = None,
    ) -> Route:
        """Register a route. ``json_contains`` matches a JSON body holding these keys and values."""
        pattern = _Pattern(method, httpx.URL(url) if url is not None else None, host, json_contains)
        if any(route._pattern == pattern for route in self._routes):
            raise ValueError(f"A route for {pattern} already exists; reuse it instead of shadowing it.")
        route = Route(pattern)
        self._routes.append(route)
        return route

    def get(self, url: str, **pattern: Any) -> Route:
        return self.route("GET", url, **pattern)

    def post(self, url: str, **pattern: Any) -> Route:
        return self.route("POST", url, **pattern)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(Call(request))
        for route in self._routes:
            if route._pattern.matches(request):
                return route._answer(request)
        raise AssertionError(f"No mocked route for {request.method} {request.url}")


def mock_httpx(monkeypatch: pytest.MonkeyPatch) -> MockRouter:
    """Send every request from httpx clients built from now on, and from ``httpx.stream``, to a new router."""
    router = MockRouter()
    transport = httpx.MockTransport(router.handle)
    real_client, real_async_client = httpx.Client, httpx.AsyncClient

    def client(**kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(**kwargs)

    def async_client(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(**kwargs)

    @contextmanager
    def stream(method: str, url: httpx.URL | str, **options: Any) -> Iterator[httpx.Response]:
        """``httpx.stream`` for request options (headers, timeout, follow_redirects and the like)."""
        with real_client(transport=transport) as http, http.stream(method, url, **options) as response:
            yield response

    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setattr(httpx, "AsyncClient", async_client)
    monkeypatch.setattr(httpx, "stream", stream)
    return router
