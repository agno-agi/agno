"""Single-worker WebRTC transport. One peer owns the media and control channel."""

import asyncio
import json
import logging
from collections import deque
from contextlib import suppress
from copy import copy
from fractions import Fraction
from math import sqrt
from os import getenv
from typing import Any, Dict, Set, Union
from uuid import uuid4

import webrtcvad
from aiortc import AudioStreamTrack, RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from av import AudioFrame, AudioResampler
from fastapi import HTTPException

from agno.agent import Agent
from agno.team import Team
from agno.voice import VoiceConfig, voice_turn
from agno.voice.base import LiveSession, StreamingVoice, _client_scope
from agno.voice.session import _VoiceTurnError

_logger = logging.getLogger("agno.voice")
if getenv("AGNO_VOICE_DEBUG", "").lower() in ("1", "true", "yes"):
    _logger.setLevel(logging.DEBUG)

_sessions: Set[asyncio.Task] = set()


class _Playback(AudioStreamTrack):
    def __init__(self) -> None:
        super().__init__()
        self.queue: asyncio.Queue[bytes] = asyncio.Queue(25)
        self.samples = 0
        self.reset()

    def reset(self) -> None:
        self.playing = False
        self.finished = False
        self.underruns = 0
        self.gap_frames = 0
        while not self.queue.empty():
            self.queue.get_nowait()

    async def recv(self) -> AudioFrame:
        # Use the base track's 20 ms clock, including during silence.
        await super().recv()
        # Start with 120 ms of audio and refill after stalls. Always drain short tails.
        if self.playing and self.queue.empty() and not self.finished:
            self.underruns += 1
            self.playing = False
        if self.queue.qsize() >= 6 or self.finished:
            self.playing = True
        if self.underruns and not self.playing:
            self.gap_frames += 1
        data = self.queue.get_nowait() if self.playing and not self.queue.empty() else b""
        frame = AudioFrame(format="s16", layout="mono", samples=480)
        frame.planes[0].update(data.ljust(960, b"\0"))
        frame.sample_rate = 24000
        frame.pts = self.samples
        frame.time_base = Fraction(1, 24000)
        self.samples += 480
        return frame


class _Detector:
    """20 ms frames with pre-roll, onset debounce and a 600 ms silence endpoint."""

    def __init__(self) -> None:
        self.vad = webrtcvad.Vad(2)
        self.pre: deque[bytes] = deque(maxlen=18)
        self.frames = bytearray()
        self.onset: deque[float] = deque(maxlen=10)
        self.background: deque[float] = deque(maxlen=60)
        self.floor = 0.0
        self.recent: deque[bool] = deque(maxlen=30)
        self.peak = 0.0
        self.cooldown = 0

    def finish(self) -> bytes:
        pcm = bytes(self.frames)
        self.frames.clear()
        self.recent.clear()
        self.onset.clear()
        # Ignore the tail of the same utterance arriving after a manual commit.
        self.cooldown = 12
        return pcm

    def feed(self, data: bytes) -> Any:
        # WebRTC VAD can stay positive on quiet background noise. Compare the
        # energy of each frame with the recent speech level as well.
        samples = memoryview(data).cast("h")
        level = sqrt(sum(sample * sample for sample in samples) / len(samples))
        self.peak = max(level, self.peak * 0.985)
        voiced = self.vad.is_speech(data, 16000) and level >= max(32, self.peak * 0.08, self.floor * 1.8)
        if self.cooldown:
            self.cooldown -= 1
            return None
        if not self.frames:
            self.pre.append(data)
            self.onset.append(level if voiced else 0.0)
            # VAD may flag a steady input at startup. Require sustained activity
            # with a changing envelope, ignoring the loudest and weakest frames.
            levels = sorted(value for value in self.onset if value)
            if len(levels) >= 6 and levels[-2] >= 1.5 * levels[1]:
                self.frames.extend(b"".join(self.pre))
                self.pre.clear()
                self.onset.clear()
                return "start"
            # Estimate the ambient level from quieter idle frames only. Freeze
            # it during an utterance so speech cannot raise its own threshold.
            self.background.append(level)
            if len(self.background) >= 25:
                self.floor = sorted(self.background)[len(self.background) // 4]
        else:
            self.frames.extend(data)
            self.recent.append(voiced)
            # A few isolated clicks should not restart the entire silence window.
            if (len(self.recent) == 30 and sum(self.recent) <= 2 and not voiced) or len(self.frames) >= 32000 * 30:
                return self.finish()
        return None


async def _answer(
    sdp: str, agent: Union[Agent, Team], session_id: str, user_id: str, context: Dict[str, Any], active: Set[str]
) -> Dict[str, str]:
    peer_id = uuid4().hex[:8]

    def debug(message: str) -> None:
        _logger.debug(f"Voice {peer_id} | {message}")

    debug("RTC offer received")
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    assert agent.voice is not None
    mode = agent.voice.mode
    typed: asyncio.Queue[str] = asyncio.Queue(1)
    output = _Playback()
    closed = asyncio.Event()
    ready = asyncio.Event()
    channel: Any = None
    turn: Any = None
    generation = 0
    playback_turn = None
    commit: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def send(kind: str, **values: str) -> None:
        if channel.bufferedAmount > 65536:
            closed.set()
            return
        channel.send(json.dumps({"type": kind, **values}))

    def interrupt(reason: str) -> None:
        nonlocal generation
        generation += 1
        if turn and not turn.done():
            debug(f"Turn {generation - 1} cancelled ({reason})")
            turn.cancel()
        output.reset()

    @pc.on("connectionstatechange")
    def state() -> None:
        debug(f"RTC {pc.connectionState}, ICE {pc.iceConnectionState}")
        if pc.connectionState in ("failed", "closed", "disconnected"):
            closed.set()

    @pc.on("datachannel")
    def on_channel(ch: Any) -> None:
        nonlocal channel
        if channel or ch.label != "voice":
            ch.close()
            return
        channel = ch
        ch.on("close", closed.set)

        @ch.on("message")
        def control(command: Any) -> None:
            if command == "interrupt":
                interrupt("interrupt button")
                send("interrupted")
            elif command == f"commit:{generation}" and not commit.done():
                commit.set_result(None)
            elif mode == "tts" and isinstance(command, str) and command.startswith("text:"):
                text = command[5:].strip()
                if text and len(text) <= 8000 and typed.empty() and (not turn or turn.done()):
                    typed.put_nowait(text)
                else:
                    send("error")
            elif command == "stop":
                closed.set()

        debug("Control channel open")
        ready.set()

    async def respond(pcm: Union[str, bytes], token: int, target: Union[Agent, Team] = agent) -> None:
        nonlocal playback_turn
        stream = voice_turn(target, pcm, session_id=session_id, user_id=user_id, **context)
        started = asyncio.get_running_loop().time()
        stage = "transcription"
        speaking = False
        buffer = bytearray()
        try:
            async for event in stream:
                if token != generation:
                    return
                elapsed = int((asyncio.get_running_loop().time() - started) * 1000)
                if event.type == "transcript":
                    debug(f"Turn {token} input ready in {elapsed} ms, starting run {event.run_id}")
                    stage = "agent"
                elif event.type == "text" and stage == "agent":
                    debug(f"Turn {token} first text at {elapsed} ms")
                    stage = "response"
                elif event.type == "done":
                    outcome = "empty transcript" if stage == "transcription" else "complete"
                    debug(f"Turn {token} {outcome} at {elapsed} ms")
                if event.type == "audio":
                    if not speaking:
                        debug(f"Turn {token} first audio at {elapsed} ms")
                        playback_turn = token
                        send("speaking")
                        speaking = True
                    buffer.extend(event.audio)
                    while len(buffer) >= 960:
                        await output.queue.put(bytes(buffer[:960]))
                        del buffer[:960]
                else:
                    if event.type in ("paused", "done"):
                        if buffer:
                            await output.queue.put(bytes(buffer))
                        output.finished = True
                        while not output.queue.empty():
                            await asyncio.sleep(0.02)
                        if speaking:
                            debug(
                                f"Turn {token} playback drained, {output.underruns} underruns ({output.gap_frames * 20} ms)"
                            )
                    send(event.type, text=event.text, run_id=event.run_id)
        except _VoiceTurnError as exc:
            if token == generation:
                debug(f"Turn {token} {stage} failed ({exc.code}), keeping RTC open")
                output.reset()
                send("turn_error", code=exc.code)
        except Exception as exc:
            debug(f"Turn {token} {stage} failed ({type(exc).__name__})")
            if token == generation:
                send("error")
        finally:
            await stream.aclose()

    async def listen_live(track: Any, provider: StreamingVoice) -> None:
        nonlocal turn, commit
        from websockets.exceptions import ConnectionClosed

        live: LiveSession | None = None
        rate = provider.input_rate

        async def microphone() -> None:
            nonlocal commit
            resampler = AudioResampler(format="s16", layout="mono", rate=rate, frame_size=rate // 50)
            pending = asyncio.create_task(track.recv())
            try:
                while True:
                    completed, _ = await asyncio.wait((pending, commit), return_when=asyncio.FIRST_COMPLETED)
                    if commit in completed:
                        commit = asyncio.get_running_loop().create_future()
                        if live:
                            await live.commit()
                    if pending in completed:
                        frame = pending.result()
                        pending = asyncio.create_task(track.recv())
                        for block in resampler.resample(frame):
                            if live:
                                await live.append(bytes(block.planes[0])[: rate // 25])
            finally:
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

        async def receive(connection: LiveSession) -> None:
            nonlocal turn
            token = None
            async for kind, value in connection.events():
                if kind == "speech":
                    interrupt("provider speech detected")
                    token = generation
                    debug(f"Turn {token} server VAD speech started")
                    send("speech", turn_id=str(token))
                elif token != generation:
                    if kind == "turn":
                        await value.discard()
                elif kind == "processing":
                    debug(f"Turn {token} server committed audio")
                    send("processing")
                elif kind == "failed":
                    send("turn_error", code="transcription_failed")
                elif kind == "turn":
                    if turn:
                        await asyncio.gather(turn, return_exceptions=True)
                    if token != generation:
                        await value.discard()
                        continue
                    target = copy(agent)
                    target.voice = VoiceConfig(realtime=value)
                    turn = asyncio.create_task(respond(b"", generation, target))

        failures = 0
        while True:
            try:
                async with provider.live() as connection:
                    live = connection
                    debug(f"Realtime connected, streaming {rate} Hz microphone with server VAD")
                    send("listening")
                    started = asyncio.get_running_loop().time()
                    tasks = [asyncio.create_task(microphone()), asyncio.create_task(receive(connection))]
                    try:
                        completed, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for task in completed:
                            task.result()
                        return
                    finally:
                        if asyncio.get_running_loop().time() - started > 10:
                            failures = 0
                        live = None
                        interrupt("provider disconnected")
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, *([turn] if turn else []), return_exceptions=True)
            except (ConnectionClosed, OSError, asyncio.TimeoutError, asyncio.QueueFull) as exc:
                failures += 1
                debug(f"Realtime disconnected ({type(exc).__name__}), attempt {failures}")
                if failures > 2:
                    send("error")
                    return
                send("reconnecting")
                await asyncio.sleep(0.25 * failures)

    async def listen(track: Any) -> None:
        nonlocal turn, commit, generation
        await asyncio.wait_for(ready.wait(), 20)
        provider = agent.voice.realtime if agent.voice else None
        if isinstance(provider, StreamingVoice):
            await listen_live(track, provider)
            return
        send("listening")
        if mode == "tts":
            while True:
                text = await typed.get()
                generation += 1
                output.reset()
                send("processing")
                turn = asyncio.create_task(respond(text, generation))
                await asyncio.gather(turn, return_exceptions=True)
        vad = _Detector()
        resampler = AudioResampler(format="s16", layout="mono", rate=16000, frame_size=320)
        received = False
        # Keep a single pending read. Silence suppression can stop incoming
        # frames entirely, so a commit must be able to wake us independently.
        pending = asyncio.create_task(track.recv())
        try:
            while True:
                completed, _ = await asyncio.wait(
                    (pending, commit), timeout=0.85 if vad.frames else None, return_when=asyncio.FIRST_COMPLETED
                )
                pcm = b""
                reason = "quiet"
                manual = commit in completed
                if manual:
                    commit = asyncio.get_running_loop().create_future()
                if vad.frames and (not completed or manual):
                    reason = "send now" if manual else "audio gap"
                    pcm = vad.finish()
                if pending in completed:
                    frame = pending.result()
                    pending = asyncio.create_task(track.recv())
                    for block in resampler.resample(frame):
                        if not received:
                            debug("First audio received, normalized to 16 kHz mono")
                            received = True
                        # Drain the microphone while waiting for the first reply.
                        # A false onset must not discard an already submitted turn.
                        # Explicit interrupt works throughout, barge-in during playback.
                        if turn and not turn.done() and playback_turn != generation:
                            continue
                        result = vad.feed(bytes(block.planes[0])[:640])
                        if result == "start":
                            interrupt("new speech during playback")
                            debug(
                                f"Turn {generation} possible speech (peak RMS {vad.peak:.0f}, ambient {vad.floor:.0f})"
                            )
                            send("speech", turn_id=str(generation))
                        elif isinstance(result, bytes):
                            pcm = result
                            if len(pcm) >= 32000 * 30:
                                reason = "duration limit"
                if pcm:
                    if turn:
                        with suppress(asyncio.CancelledError):
                            await turn
                    debug(f"Turn {generation} ended ({reason}), {len(pcm) // 32} ms of audio ({mode})")
                    send("processing")
                    turn = asyncio.create_task(respond(pcm, generation))
        finally:
            pending.cancel()
            commit.cancel()
            await asyncio.gather(pending, return_exceptions=True)

    async def supervise(track: Any) -> None:
        async with _client_scope():
            await maintain(track)

    async def maintain(track: Any) -> None:
        listener = asyncio.create_task(listen(track))
        listener.add_done_callback(lambda _: closed.set())
        try:
            await asyncio.wait_for(closed.wait(), 900)
            if listener.done() and not listener.cancelled():
                error = listener.exception()
                if error:
                    debug(f"Audio receiver stopped ({type(error).__name__})")
        except asyncio.TimeoutError:
            debug("Session timed out")
        finally:
            listener.cancel()
            interrupt("connection closed")
            await asyncio.gather(listener, *([turn] if turn else []), return_exceptions=True)
            await pc.close()
            active.discard(session_id)

    try:
        if sdp.count("m=audio ") != 1 or sdp.count("m=application ") != 1 or sdp.count("m=") != 2:
            raise ValueError("Expected one microphone and one control channel")
        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="offer"))
        track = pc.getReceivers()[0].track
        if mode != "tts" and (not track or track.kind != "audio"):
            raise ValueError("Missing microphone")
        if mode != "stt":
            pc.addTrack(output)
        if mode == "tts":
            if track is not None:
                raise ValueError("Expected receive-only offer")
            pc.getTransceivers()[0].direction = "sendonly"
        await pc.setLocalDescription(await pc.createAnswer())
        if mode in ("cascade", "realtime") and pc.getTransceivers()[0].currentDirection != "sendrecv":
            raise ValueError("Voice requires bidirectional audio")
        answer = pc.localDescription
        task = asyncio.create_task(supervise(track))
        _sessions.add(task)
        task.add_done_callback(_sessions.discard)
        return {"type": "answer", "sdp": answer.sdp}
    except asyncio.CancelledError:
        await pc.close()
        raise
    except Exception as exc:
        await pc.close()
        debug(f"Negotiation failed ({type(exc).__name__})")
        raise HTTPException(400, "Invalid voice offer") from exc
