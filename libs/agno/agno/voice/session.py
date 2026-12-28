from __future__ import annotations

import asyncio
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncGenerator,
    Awaitable,
    Callable,
    Literal,
    Optional,
    Union,
)
from uuid import uuid4

from agno.run import team as team_events
from agno.run.agent import (
    RunCancelledEvent,
    RunContentEvent,
    RunErrorEvent,
    RunPausedEvent,
    ToolCallStartedEvent,
)
from agno.run.background import voice_turn_progress
from agno.voice.base import RealtimeProvider, StreamingVoice, Synthesizer, Transcriber, _client_scope, _VoiceTurnError

if TYPE_CHECKING:
    from agno.agent import Agent
    from agno.team import Team


@dataclass(frozen=True)
class VoiceConfig:
    stt: Optional[Transcriber] = None
    tts: Optional[Synthesizer] = None
    realtime: Optional[RealtimeProvider] = None

    def __post_init__(self) -> None:
        if self.realtime is not None and (self.stt is not None or self.tts is not None):
            raise ValueError("Use realtime separately from stt and tts")
        if self.realtime is None and self.stt is None and self.tts is None:
            raise ValueError("Configure stt, tts or realtime")

    @property
    def continuous_input(self) -> bool:
        return isinstance(self.realtime, StreamingVoice)

    @property
    def mode(self) -> str:
        if self.realtime is not None:
            return "realtime"
        if self.stt is None:
            return "tts"
        return "cascade" if self.tts is not None else "stt"


@dataclass(frozen=True)
class VoiceEvent:
    type: Literal["transcript", "text", "tool", "progress", "audio", "paused", "done"]
    run_id: str
    text: str = ""
    audio: bytes = b""


def _spoken(text: str) -> str:
    text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}|>|[-+*])\s+", "", text)
    text = re.sub(r"\*\*|__|`+|~~|(?<!\w)[*_]|[*_](?!\w)", "", text)
    return " ".join(text.split())


def _boundary(text: str) -> int:
    # Wait for whitespace after punctuation so a token ending in '3.' can
    # still become '3.14'. Keep short sentences together for prosody.
    for match in re.finditer(r'[.!?]["”\']?(?=\s)|\n', text[:260]):
        if match.end() >= 55 and not re.search(r"\b(?:Dr|Mr|Ms|Mrs|e\.g|i\.e)\.$", text[: match.end()]):
            return match.end()
    if len(text) < 260:
        return 0
    split = max(text.rfind(sep, 110, 250) for sep in (", ", "; ", ": "))
    if split >= 0:
        return split + 1
    space = text.rfind(" ", 1, 250)
    return space if space > 0 else 250


def _voice_target(component: Union[Agent, Team]) -> Union[Agent, Team]:
    """Keep the turn-local audio model out of member model inheritance and back-references."""
    from copy import copy

    from agno.agent import Agent
    from agno.team import Team

    target = copy(component)
    if isinstance(target, Team):
        if isinstance(target.members, list):
            target.members = [_voice_target(m) if isinstance(m, (Team, Agent)) else m for m in target.members]
        # Bind members and helpers to the configured text model before replacing the leader.
        target.initialize_team()
    return target


async def voice_turn(
    agent: Union[Agent, Team], pcm: Union[bytes, str], *, session_id: str, user_id: str, **context: Any
) -> AsyncGenerator[VoiceEvent, None]:
    """Accept typed input for TTS-only agents and 16 kHz PCM for other modes."""
    config = agent.voice
    if config is None:
        raise ValueError("Voice is disabled")
    if isinstance(pcm, str) != (config.mode == "tts"):
        raise ValueError("TTS-only requires text, other voice modes require PCM")
    run_id = str(uuid4())
    # The caller can discard a transcript before starting the agent run.
    acknowledged = asyncio.Event()
    closing = False
    # The producer reads Realtime independently of the paced WebRTC consumer.
    # Bound lookahead to 120 seconds of 20 ms PCM frames, including text events.
    # Never block the socket reader on playout or silently discard audio.
    realtime = config.realtime is not None
    events: asyncio.Queue[Union[VoiceEvent, Exception]] = asyncio.Queue(6000 if realtime else 32)

    async def publish(event: VoiceEvent) -> None:
        if realtime:
            if events.full():
                raise _VoiceTurnError("reply_too_long")
            events.put_nowait(event)
        else:
            await events.put(event)

    async def audio(data: bytes) -> None:
        # Bound the amount of audio queued even when a provider yields large chunks.
        for offset in range(0, len(data), 960):
            await publish(VoiceEvent("audio", run_id, audio=data[offset : offset + 960]))

    async def run() -> None:
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(_client_scope())
            target = agent
            if isinstance(pcm, str):
                transcript = pcm
            elif config.realtime is not None:
                transcript, model = await stack.enter_async_context(config.realtime.connect(pcm, audio))
                target = _voice_target(agent)
                target.model = model
            else:
                assert config.stt is not None
                transcript = await config.stt(pcm)
            transcript = transcript.strip()
            if not transcript:
                return
            await events.put(VoiceEvent("transcript", run_id, transcript))
            await acknowledged.wait()
            speech = _Speech(config.tts, audio) if config.tts is not None else None
            next_notice = 0.0

            async def progress(text: str) -> None:
                nonlocal next_notice
                now = asyncio.get_running_loop().time()
                if now < next_notice:
                    return
                next_notice = now + 25
                await publish(VoiceEvent("progress", run_id, text))
                if speech:
                    await speech.submit(text)
                elif realtime:
                    speak = getattr(target.model, "_speak_progress", None)
                    if speak is not None:
                        await speak(text)

            marker = voice_turn_progress.set((run_id, progress))
            stack.callback(voice_turn_progress.reset, marker)
            stream = target.arun(
                transcript,
                session_id=session_id,
                user_id=user_id,
                run_id=run_id,
                stream=True,
                stream_events=True,
                **context,
            )
            pending = ""
            suspended = False
            try:
                async for event in stream:
                    if getattr(event, "run_id", None) != run_id:
                        continue
                    suspended = True
                    if isinstance(event, (RunContentEvent, team_events.RunContentEvent)) and isinstance(
                        event.content, str
                    ):
                        await publish(VoiceEvent("text", run_id, event.content))
                        if speech:
                            pending += event.content
                            while end := _boundary(pending):
                                await speech.submit(pending[:end])
                                pending = pending[end:].lstrip()
                    elif isinstance(event, (ToolCallStartedEvent, team_events.ToolCallStartedEvent)):
                        await publish(VoiceEvent("tool", run_id))
                    elif isinstance(event, (RunPausedEvent, team_events.RunPausedEvent)):
                        suspended = False
                        await events.put(VoiceEvent("paused", run_id))
                        return
                    elif isinstance(
                        event,
                        (RunErrorEvent, RunCancelledEvent, team_events.RunErrorEvent, team_events.RunCancelledEvent),
                    ):
                        suspended = False
                        if realtime and events.full():
                            raise _VoiceTurnError("reply_too_long")
                        raise RuntimeError("Voice run stopped")
                    suspended = False
                if speech:
                    await speech.submit(pending)
                    await speech.finish()
            finally:
                if speech:
                    await speech.close()
                if suspended:
                    await target.acancel_run(run_id)
                if hasattr(stream, "aclose"):
                    await stream.aclose()

    async def produce() -> None:
        try:
            await run()
        except asyncio.CancelledError:
            if not closing:
                await events.put(RuntimeError("Voice provider cancelled"))
            raise
        except Exception as exc:
            if not closing:
                await events.put(exc)
        else:
            if not closing:
                await events.put(VoiceEvent("done", run_id))

    task = asyncio.create_task(produce())
    try:
        while True:
            event = await events.get()
            if isinstance(event, Exception):
                raise event
            yield event
            if event.type == "transcript":
                acknowledged.set()
            if event.type in ("paused", "done"):
                break
    finally:
        closing = True
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class _Speech:
    """Synthesize two phrases concurrently. Only the oldest may write to playback."""

    def __init__(self, synth: Synthesizer, emit: Callable[[bytes], Awaitable[None]]):
        self.synth = synth
        self.emit = emit
        self.jobs: list[asyncio.Task[None]] = []

    async def submit(self, phrase: str) -> None:
        text = _spoken(phrase)
        if not text:
            return
        if len(self.jobs) == 2:
            await self.jobs.pop(0)
        previous = self.jobs[-1] if self.jobs else None

        async def generate() -> None:
            # Hold at most one second of lookahead before applying backpressure.
            buffered = bytearray()
            async for chunk in self.synth(text):
                if previous and not previous.done() and len(buffered) < 48000:
                    buffered.extend(chunk)
                    continue
                if previous:
                    await previous
                if buffered:
                    await self.emit(bytes(buffered))
                    buffered.clear()
                await self.emit(chunk)
            if previous:
                await previous
            if buffered:
                await self.emit(bytes(buffered))

        self.jobs.append(asyncio.create_task(generate()))

    async def finish(self) -> None:
        await asyncio.gather(*self.jobs)

    async def close(self) -> None:
        for job in self.jobs:
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)
