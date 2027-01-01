"""Shared voice contracts and connection-scoped provider resources."""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AsyncExitStack, asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, AsyncContextManager, AsyncIterator, Awaitable, Callable, ClassVar, Optional, Protocol

from agno.models.base import Model


class _VoiceTurnError(RuntimeError):
    """A failed turn that leaves the browser connection usable."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Transcriber(Protocol):
    async def __call__(self, pcm: bytes) -> str:
        """Transcribe a completed utterance of mono 16 kHz signed 16-bit little-endian PCM."""
        ...


class Synthesizer(Protocol):
    def __call__(self, text: str) -> AsyncIterator[bytes]:
        """Stream mono 24 kHz signed 16-bit little-endian PCM."""
        ...


class RealtimeProvider(Protocol):
    def connect(self, pcm: bytes, emit: Callable[[bytes], Awaitable[None]]) -> AsyncContextManager[tuple[str, Model]]:
        """Bind an Agno model to an audio turn and return its input transcript."""
        ...


class Voice(ABC):
    """Provider configuration. Connections and turn state stay local to a call."""

    provider: ClassVar[Optional[str]] = None
    model: str

    @staticmethod
    @asynccontextmanager
    async def _client(factory: Callable[[], Any]) -> AsyncIterator[Any]:
        """Share each provider client only within the current peer or SDK turn."""
        async with _client_scope() as get_client:
            yield await get_client(factory)


@dataclass(frozen=True)
class RealtimeVoice(Voice):
    model: str
    voice: str

    @abstractmethod
    def connect(self, pcm: bytes, emit: Callable[[bytes], Awaitable[None]]) -> AsyncContextManager[tuple[str, Model]]:
        """Bind one 16 kHz input utterance to an agent model emitting 24 kHz PCM."""
        ...


class LiveSession(Protocol):
    async def append(self, pcm: bytes) -> None: ...
    async def commit(self) -> None: ...
    def events(self) -> AsyncIterator[tuple[str, Any]]: ...


class StreamingVoice(RealtimeVoice):
    """A realtime provider that accepts continuous microphone frames and emits speech boundaries."""

    input_rate: ClassVar[int] = 24000

    @abstractmethod
    def live(self) -> AsyncContextManager[LiveSession]: ...


_scope: ContextVar[Optional[Any]] = ContextVar("voice_clients", default=None)


@asynccontextmanager
async def _client_scope() -> AsyncIterator[Any]:
    existing = _scope.get()
    if existing is not None:
        yield existing
        return
    async with AsyncExitStack() as stack:
        clients: dict[Any, Any] = {}

        async def get_client(factory: Callable[[], Any]) -> Any:
            if factory not in clients:
                clients[factory] = await stack.enter_async_context(factory())
            return clients[factory]

        token = _scope.set(get_client)
        try:
            yield get_client
        finally:
            _scope.reset(token)
