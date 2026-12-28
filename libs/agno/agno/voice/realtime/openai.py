"""OpenAI Realtime audio with Agno-owned history and tool execution."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Awaitable, Callable
from uuid import uuid4

from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.voice.base import StreamingVoice, _VoiceTurnError
from agno.voice.openai import _openai_client
from agno.voice.realtime.base import _RealtimeModel


def _encode(pcm: bytes) -> str:
    from av import AudioFrame, AudioResampler

    frame = AudioFrame(format="s16", layout="mono", samples=len(pcm) // 2)
    frame.sample_rate = 16000
    frame.planes[0].update(pcm)
    resampler = AudioResampler(format="s16", layout="mono", rate=24000)
    frames = resampler.resample(frame) + resampler.resample(None)
    return base64.b64encode(b"".join(bytes(f.planes[0])[: f.samples * 2] for f in frames)).decode()


async def _receive(socket: Any) -> dict[str, Any]:
    event = json.loads(await asyncio.wait_for(socket.recv_bytes(), timeout=30))
    if event["type"] in ("error", "conversation.item.input_audio_transcription.failed"):
        raise RuntimeError("Realtime provider rejected the turn")
    return event


@dataclass(frozen=True)
class OpenAIRealtime(StreamingVoice):
    provider = "OpenAI"
    model: str = "gpt-realtime-2.1"
    voice: str = "marin"
    transcription_model: str = "gpt-4o-mini-transcribe"

    @asynccontextmanager
    async def connect(self, pcm: bytes, emit: Callable[[bytes], Awaitable[None]]) -> AsyncIterator[tuple[str, Model]]:
        """Use a fresh provider conversation for each committed utterance."""
        from websockets.exceptions import ConnectionClosed

        # Retry only setup and transcription. Once handed to the agent a turn
        # may have side effects, even if the listener hasn't heard anything.
        for attempt in range(2):
            started = False
            try:
                async with self._open_turn(pcm, emit) as (transcript, model):
                    started = True
                    try:
                        yield transcript, model
                    except Exception as exc:
                        # Agent.arun may wrap provider exceptions in a RunErrorEvent.
                        if model.failure is not None:
                            raise model.failure from exc
                        raise
                return
            except (ConnectionClosed, OSError, asyncio.TimeoutError) as exc:
                if started or attempt:
                    raise _VoiceTurnError("realtime_connection") from exc
                logging.getLogger("agno.voice").debug("Realtime connection lost before run, retrying once")
                await asyncio.sleep(0.25)

    async def _configure(self, socket: Any, detection: dict[str, Any] | None) -> None:
        fmt = {"type": "audio/pcm", "rate": 24000}
        session = {
            "type": "realtime",
            "output_modalities": ["audio"],
            "audio": {
                "input": {
                    "format": fmt,
                    "turn_detection": detection,
                    "transcription": {"model": self.transcription_model},
                },
                "output": {"format": fmt, "voice": self.voice},
            },
        }
        await socket.send_raw(json.dumps({"type": "session.update", "session": session}))
        while (await _receive(socket))["type"] != "session.updated":
            pass

    @asynccontextmanager
    async def live(self) -> AsyncIterator[_Live]:
        """One upstream socket per WebRTC peer. Agno alone initiates responses."""
        async with self._client(_openai_client) as client:
            async with client.realtime.connect(model=self.model) as socket:
                await self._configure(
                    socket,
                    {
                        "type": "server_vad",
                        "threshold": 0.5,
                        "prefix_padding_ms": 300,
                        "silence_duration_ms": 500,
                        "create_response": False,
                        "interrupt_response": False,
                    },
                )
                yield _Live(socket, self.model)

    @asynccontextmanager
    async def _open_turn(
        self, pcm: bytes, emit: Callable[[bytes], Awaitable[None]]
    ) -> AsyncIterator[tuple[str, _OpenAIModel]]:
        async with self._client(_openai_client) as client:
            async with client.realtime.connect(model=self.model) as socket:
                await self._configure(socket, None)
                await socket.send_raw(json.dumps({"type": "input_audio_buffer.append", "audio": _encode(pcm)}))
                await socket.send_raw(json.dumps({"type": "input_audio_buffer.commit"}))
                while True:
                    event = await _receive(socket)
                    if event["type"] == "conversation.item.input_audio_transcription.completed":
                        break
                transcript = event["transcript"].strip()
                model = _OpenAIModel(id=self.model, provider="OpenAI", name="OpenAIRealtime")
                model.socket = socket
                model.emit = emit
                model.transcript = transcript
                model.item_id = event["item_id"]
                yield transcript, model


class _OpenAIModel(_RealtimeModel):
    """Turn-local bridge for Agent.arun(stream=True). Never persist the audio or socket."""

    live: _Live | None = None
    socket: Any
    item_id: str

    def _request(self, messages: list[Message], tools: Any, choice: Any) -> dict[str, Any]:
        # Text models can persist longer IDs than Realtime accepts. Map both halves
        # of each call together without changing stored history or live tool IDs.
        aliases: dict[str, str] = {}

        def call_id(value: str) -> str:
            if re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", value):
                return value
            if value not in aliases:
                aliases[value] = uuid4().hex
            return aliases[value]

        instructions = []
        items: list[dict[str, Any]] = []
        latest = next((m for m in reversed(messages) if m.role == "user"), None)
        for m in messages:
            text = m.get_content_string()
            if m.role in ("system", "developer"):
                instructions.append(text)
            elif m is latest and text.strip() == self.transcript:
                # If a hook rewrote the prompt, respect that change and use text instead.
                items.append({"type": "item_reference", "id": self.item_id})
            elif m.role == "tool":
                items.append({"type": "function_call_output", "call_id": call_id(m.tool_call_id or ""), "output": text})
            elif m.role in ("user", "assistant") and text:
                kind = "input_text" if m.role == "user" else "output_text"
                items.append({"type": "message", "role": m.role, "content": [{"type": kind, "text": text}]})
            for call in m.tool_calls or []:
                fn = call["function"]
                items.append(
                    {
                        "type": "function_call",
                        "name": fn["name"],
                        "arguments": fn["arguments"],
                        "call_id": call_id(call["id"]),
                    }
                )
        response: dict[str, Any] = {"conversation": "none", "input": items, "output_modalities": ["audio"]}
        if instructions:
            response["instructions"] = "\n\n".join(instructions)
        if tools:
            functions = []
            for tool in tools:
                if tool.get("type") != "function" or "function" not in tool:
                    raise ValueError("Realtime supports Agno function tools only")
                fn = tool["function"]
                functions.append(
                    {
                        "type": "function",
                        **{k: fn[k] for k in ("name", "parameters", "description") if fn.get(k) is not None},
                    }
                )
            response["tools"] = functions
            if choice:
                if isinstance(choice, dict) and "function" in choice:
                    choice = {"type": "function", "name": choice["function"]["name"]}
                response["tool_choice"] = choice
        return {"type": "response.create", "response": response}

    async def _speak_progress(self, text: str) -> None:
        # While Agno waits for a tool, the model has finished its previous response.
        # This out-of-conversation utterance has no tools or conversation history.
        if not self.live or self.live.response_id:
            return
        messages = [
            Message(role="system", content="Read the following short status update verbatim. Say nothing else."),
            Message(role="user", content=text),
        ]
        try:
            async for _ in self._stream(messages):
                pass
        except (_VoiceTurnError, asyncio.TimeoutError, RuntimeError):
            await self.live.cancel()
            logging.getLogger("agno.voice").debug("Skipped spoken progress update")

    async def _stream(self, messages: list[Message], **kwargs: Any) -> AsyncIterator[ModelResponse]:
        request = self._request(messages, kwargs.get("tools"), kwargs.get("tool_choice"))
        if self.live:
            await self.live.request(request)
        else:
            await self.socket.send_raw(json.dumps(request))
        while True:
            event = await asyncio.wait_for(self.live.replies.get(), 30) if self.live else await _receive(self.socket)
            kind = event["type"]
            if kind == "error":
                raise _VoiceTurnError("request_rejected")
            if kind == "response.output_audio.delta":
                await self.emit(base64.b64decode(event["delta"], validate=True))
            elif kind in ("response.output_audio_transcript.delta", "response.output_text.delta"):
                yield ModelResponse(role="assistant", content=event["delta"])
            elif kind == "response.output_item.done" and event["item"]["type"] == "function_call":
                item = event["item"]
                yield ModelResponse(
                    role="assistant",
                    tool_calls=[
                        {
                            "type": "function",
                            "id": item["call_id"],
                            "function": {"name": item["name"], "arguments": item["arguments"]},
                        }
                    ],
                )
            elif kind == "response.done":
                if event["response"]["status"] != "completed":
                    raise RuntimeError("Incomplete realtime response")
                usage = event["response"].get("usage") or {}
                yield ModelResponse(
                    role="assistant",
                    response_usage=MessageMetrics(
                        input_tokens=usage.get("input_tokens", 0),
                        output_tokens=usage.get("output_tokens", 0),
                        total_tokens=usage.get("total_tokens", 0),
                    ),
                )
                return


class _Live:
    """Single socket reader. Route input by item ID and output by response ID."""

    def __init__(self, socket: Any, model: str):
        self.socket = socket
        self.model = model
        self.replies: asyncio.Queue[dict[str, Any]] = asyncio.Queue(256)
        self.request_id: str | None = None
        self.response_id: str | None = None
        self.item: str | None = None
        self.speaking = False
        self.frames = 0

    async def _send(self, kind: str, **values: Any) -> None:
        await self.socket.send_raw(json.dumps({"type": kind, **values}))

    async def append(self, pcm: bytes) -> None:
        await self._send("input_audio_buffer.append", audio=base64.b64encode(pcm).decode())

        if self.speaking:
            self.frames += 1
            if self.frames >= 1500:
                await self.commit()

    async def commit(self) -> None:
        if self.speaking:
            await self._send("input_audio_buffer.commit")
            self.speaking = False

    async def request(self, request: dict[str, Any]) -> None:
        self.request_id = uuid4().hex
        self.response_id = None
        request["event_id"] = self.request_id
        request["response"]["metadata"] = {"agno_request": self.request_id}
        await self.socket.send_raw(json.dumps(request))

    async def cancel(self) -> None:
        response_id = self.response_id
        self.response_id = self.request_id = None
        while not self.replies.empty():
            self.replies.get_nowait()
        if response_id:
            await self._send("response.cancel", response_id=response_id)

    async def events(self) -> AsyncIterator[tuple[str, Any]]:
        deadline: float | None = None
        loop = asyncio.get_running_loop()
        while True:
            # Idle microphone sessions can legitimately have no events for minutes.
            if deadline is None:
                raw = await self.socket.recv_bytes()
            else:
                raw = await asyncio.wait_for(self.socket.recv_bytes(), deadline - loop.time())
            event = json.loads(raw)
            kind = event["type"]
            if kind == "input_audio_buffer.speech_started":
                self.item = event["item_id"]
                self.frames = 0
                deadline = loop.time() + 35
                self.speaking = True
                yield "speech", None
            elif kind == "input_audio_buffer.committed":
                if self.item is None:
                    continue
                # Manual commit may assign a new item ID.
                self.item = event["item_id"]
                self.speaking = False
                deadline = loop.time() + 30
                yield "processing", None
            elif kind in (
                "conversation.item.input_audio_transcription.completed",
                "conversation.item.input_audio_transcription.failed",
            ):
                item_id = event["item_id"]
                if item_id != self.item:
                    await self._send("conversation.item.delete", item_id=item_id)
                    continue
                self.item = None
                deadline = None
                self.speaking = False
                if kind.endswith(".failed"):
                    await self._send("conversation.item.delete", item_id=item_id)
                    yield "failed", None
                else:
                    yield "turn", _Committed(self, item_id, event["transcript"].strip())
            elif kind == "response.created":
                response = event["response"]
                if self.request_id and (response.get("metadata") or {}).get("agno_request") == self.request_id:
                    self.response_id = response["id"]
                else:
                    # Barge-in can win the race with response.created.
                    await self._send("response.cancel", response_id=response["id"])
            elif kind == "error":
                code = event.get("error", {}).get("code")
                if code not in (
                    "response_cancel_not_active",
                    "input_audio_buffer_commit_empty",
                    "item_delete_invalid_item_id",
                ):
                    error = event["error"]
                    logging.getLogger("agno.voice").debug(
                        "Realtime event rejected (code=%s, param=%s)", code, error.get("param")
                    )
                    if self.request_id and error.get("event_id") == self.request_id:
                        self.replies.put_nowait(event)
                    else:
                        raise RuntimeError("Realtime event rejected")
            elif kind.startswith("response."):
                rid = event.get("response_id") or event.get("response", {}).get("id")
                if not rid or rid != self.response_id:
                    continue
                if kind == "response.done":
                    self.response_id = None
                # Never wait for playback here. The reader also owns incoming VAD.
                self.replies.put_nowait(event)


@dataclass
class _Committed:
    live: _Live
    item_id: str
    transcript: str

    async def discard(self) -> None:
        await self.live._send("conversation.item.delete", item_id=self.item_id)

    @asynccontextmanager
    async def connect(self, pcm: bytes, emit: Callable[[bytes], Awaitable[None]]) -> AsyncIterator[tuple[str, Model]]:
        model = _OpenAIModel(id=self.live.model, provider="OpenAI", name="OpenAIRealtime")
        model.live = self.live
        model.item_id = self.item_id
        model.transcript = self.transcript
        model.emit = emit
        try:
            yield self.transcript, model
        except Exception as exc:
            if model.failure:
                raise model.failure from exc
            raise
        finally:
            await self.live.cancel()
            # The agent owns history. Retire provider input after all tool rounds.
            await self.discard()
