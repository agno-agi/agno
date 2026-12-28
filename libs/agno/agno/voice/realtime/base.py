"""Agno model bridge used only inside an asynchronous voice turn."""

from __future__ import annotations

import asyncio
from abc import abstractmethod
from typing import Any, AsyncIterator, Awaitable, Callable

from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.voice.base import _VoiceTurnError


class _RealtimeModel(Model):
    failure: _VoiceTurnError | None = None
    emit: Callable[[bytes], Awaitable[None]]
    transcript: str

    @abstractmethod
    def _stream(self, messages: list[Message], **kwargs: Any) -> AsyncIterator[ModelResponse]: ...

    async def ainvoke_stream(self, messages: list[Message], **kwargs: Any) -> AsyncIterator[ModelResponse]:
        from websockets.exceptions import ConnectionClosed

        try:
            async for delta in self._stream(messages, **kwargs):
                yield delta
        except (ConnectionClosed, OSError, asyncio.TimeoutError) as exc:
            self.failure = _VoiceTurnError("realtime_connection")
            raise self.failure from exc
        except _VoiceTurnError as exc:
            self.failure = exc
            raise

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        raise RuntimeError("Realtime voice requires an async streaming turn")

    async def ainvoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        raise RuntimeError("Realtime voice requires an async streaming turn")

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Realtime voice requires an async streaming turn")

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response
