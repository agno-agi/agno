import asyncio
import threading
import time

import pytest

from agno.models.openai import OpenAIChat, OpenAIDecisions, OpenAIResponses
from agno.utils.openai import _dispose_stale_async_client


class _FakeOpenAIClient:
    def __init__(self, **kwargs):
        self._closed = False

    def is_closed(self):
        return self._closed


class _FakeAsyncOpenAIClient:
    def __init__(self, **kwargs):
        self._closed = False

    def is_closed(self):
        return self._closed

    # OpenAIDecisions.get_async_client() runs _require_decisions() on the client
    decisions = None


# Each model class imports the async OpenAI client under its own name
_ASYNC_CLIENT_PATCH_TARGETS = {
    OpenAIChat: "agno.models.openai.chat.AsyncOpenAIClient",
    OpenAIResponses: "agno.models.openai.responses.AsyncOpenAI",
    OpenAIDecisions: "agno.models.openai.decisions.AsyncOpenAI",
}


def test_sync_client_persistence(monkeypatch):
    monkeypatch.setattr("agno.models.openai.chat.OpenAIClient", _FakeOpenAIClient)

    model = OpenAIChat(id="gpt-4o-mini", api_key="test-key")

    # First call should create a new client
    first_client = model.get_client()
    assert first_client is not None

    # Second call should reuse the same client
    second_client = model.get_client()
    assert second_client is not None
    assert second_client is first_client

    # Third call should also reuse the same client
    third_client = model.get_client()
    assert third_client is not None
    assert third_client is first_client


def test_sync_client_recreated_when_closed(monkeypatch):
    monkeypatch.setattr("agno.models.openai.chat.OpenAIClient", _FakeOpenAIClient)

    model = OpenAIChat(id="gpt-4o-mini", api_key="test-key")

    # First call creates the client
    first_client = model.get_client()
    assert first_client is not None

    # Simulate the client being closed
    first_client._closed = True

    # Next call should create a new client since the old one is closed
    new_client = model.get_client()
    assert new_client is not None
    assert new_client is not first_client


def test_async_client_persistence(monkeypatch):
    monkeypatch.setattr("agno.models.openai.chat.AsyncOpenAIClient", _FakeAsyncOpenAIClient)

    model = OpenAIChat(id="gpt-4o-mini", api_key="test-key")

    # First call should create a new async client
    first_client = model.get_async_client()
    assert first_client is not None

    # Second call should reuse the same async client
    second_client = model.get_async_client()
    assert second_client is not None
    assert second_client is first_client

    # Third call should also reuse the same async client
    third_client = model.get_async_client()
    assert third_client is not None
    assert third_client is first_client


def test_async_client_recreated_when_closed(monkeypatch):
    monkeypatch.setattr("agno.models.openai.chat.AsyncOpenAIClient", _FakeAsyncOpenAIClient)

    model = OpenAIChat(id="gpt-4o-mini", api_key="test-key")

    # First call creates the async client
    first_client = model.get_async_client()
    assert first_client is not None

    # Simulate the client being closed
    first_client._closed = True

    # Next call should create a new async client since the old one is closed
    new_client = model.get_async_client()
    assert new_client is not None
    assert new_client is not first_client


@pytest.mark.parametrize("model_cls", [OpenAIChat, OpenAIResponses, OpenAIDecisions])
def test_async_client_rebuilt_on_new_event_loop(monkeypatch, model_cls):
    monkeypatch.setattr(_ASYNC_CLIENT_PATCH_TARGETS[model_cls], _FakeAsyncOpenAIClient)

    model = model_cls(id="gpt-4o-mini", api_key="test-key")

    async def first_run():
        return model.get_async_client(), asyncio.get_running_loop()

    first_client, first_loop = asyncio.run(first_run())

    async def second_run():
        client = model.get_async_client()
        # Repeated calls on the same loop still return the cached client
        assert model.get_async_client() is client
        return client, asyncio.get_running_loop()

    second_client, second_loop = asyncio.run(second_run())

    # An async client's connection pool is bound to the loop it is used on, so the second
    # event loop must get a new client instead of the stale one from the first loop
    assert second_client is not first_client
    assert first_loop is not second_loop
    assert model._async_client_loop is second_loop


def test_user_provided_async_client_kept_across_loops(monkeypatch):
    monkeypatch.setattr("agno.models.openai.chat.AsyncOpenAIClient", _FakeAsyncOpenAIClient)

    model = OpenAIChat(id="gpt-4o-mini", api_key="test-key")
    user_client = _FakeAsyncOpenAIClient()
    model.async_client = user_client  # type: ignore[assignment]

    async def run():
        return model.get_async_client()

    # A client the user set themselves is kept, on every loop
    assert asyncio.run(run()) is user_client
    assert asyncio.run(run()) is user_client


def test_dispose_stale_async_client_closes_on_running_loop():
    class _CloseableClient:
        def __init__(self):
            self._closed = False

        def is_closed(self):
            return self._closed

        async def aclose(self):
            self._closed = True

    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    try:
        client = _CloseableClient()
        _dispose_stale_async_client(client, loop)
        for _ in range(100):
            if client.is_closed():
                break
            time.sleep(0.01)
        # The stale client is closed on its own loop, without blocking the caller
        assert client.is_closed()
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
