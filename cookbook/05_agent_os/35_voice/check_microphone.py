"""Check local microphone -> WebRTC -> Agno speech detection without an API key."""

import argparse
import asyncio
import json
import logging
import math
import os
import time
import wave
from fractions import Fraction
from pathlib import Path

from agno.agent import Agent
from agno.voice import VoiceConfig
from agno.voice.webrtc import _answer
from aiortc import (
    AudioStreamTrack,
    RTCConfiguration,
    RTCPeerConnection,
    RTCSessionDescription,
)
from av import AudioFrame


class InputTrack(AudioStreamTrack):
    """Read 20 ms of mono PCM at a time, without storing a recording."""

    def __init__(self, source, rate, from_file):
        super().__init__()
        self.source = source
        self.rate = rate
        self.from_file = from_file
        self.samples = 0
        self.peak = 0
        self.has_signal = False
        self.overflows = 0
        self.ready = asyncio.Event()

    async def recv(self):
        await self.ready.wait()
        count = self.rate // 50
        if self.from_file:
            await asyncio.sleep(0.02)
            data = self.source.readframes(count).ljust(count * 2, b"\0")
        else:
            data, overflow = await asyncio.to_thread(self.source.read, count)
            self.overflows += int(overflow)
            data = bytes(data)
        self.peak = max(self.peak, max(map(abs, memoryview(data).cast("h"))))
        self.has_signal = self.has_signal or self.peak > 0
        frame = AudioFrame(format="s16", layout="mono", samples=count)
        frame.planes[0].update(data)
        frame.sample_rate = self.rate
        frame.time_base = Fraction(1, self.rate)
        frame.pts = self.samples
        self.samples += count
        return frame


async def check(track, seconds, quiet):
    captured = b""

    async def inspect_audio(pcm: bytes) -> str:
        nonlocal captured
        print(
            f"Received {len(pcm) / 32000:.2f} s at the transcription input.", flush=True
        )
        captured = pcm
        # An empty transcript prevents agent execution.
        return ""

    agent = Agent(voice=VoiceConfig(stt=inspect_audio), telemetry=False)
    peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    peer.addTrack(track)
    channel = peer.createDataChannel("voice")
    events = asyncio.Queue()
    channel.on("message", lambda data: events.put_nowait(json.loads(data)["type"]))
    active = {"mic-check"}
    try:
        await peer.setLocalDescription(await peer.createOffer())
        answer = await _answer(
            peer.localDescription.sdp, agent, "mic-check", "local", {}, active
        )
        await peer.setRemoteDescription(RTCSessionDescription(**answer))
        if await asyncio.wait_for(events.get(), 10) != "listening":
            raise SystemExit("WebRTC did not become ready.")
        if not track.from_file:
            track.source.start()
            if quiet:
                print(
                    f"Stay quiet for {seconds} seconds. Any detected turn fails this check.",
                    flush=True,
                )
            else:
                print(
                    "Speak a short sentence now, then pause for one second.", flush=True
                )
        track.ready.set()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        last_level = loop.time()
        detected = False
        while loop.time() < deadline:
            try:
                event = await asyncio.wait_for(
                    events.get(), min(1, deadline - loop.time())
                )
            except asyncio.TimeoutError:
                event = None
            if event == "speech":
                if quiet:
                    raise SystemExit(
                        "FAIL   Possible speech detected during the quiet check."
                    )
                detected = True
                print("Possible speech. Waiting for a pause.", flush=True)
            elif event == "done" and captured:
                print("Audio delivery confirmed. Speech content has not been verified.")
                return captured
            elif event == "error" or peer.connectionState in ("closed", "failed"):
                raise SystemExit("FAIL   Voice connection or receiver failed.")
            if loop.time() - last_level >= 2:
                level = 20 * math.log10(track.peak / 32768) if track.peak else None
                label = f"{level:.1f} dBFS" if level is not None else "silence"
                print(
                    f"Input peak {label} | {track.samples / track.rate:.1f} s captured",
                    flush=True,
                )
                track.peak = 0
                last_level = loop.time()
        if not track.samples:
            raise SystemExit(
                "FAIL   No input frames. Check the device and microphone permission."
            )
        if not track.has_signal:
            raise SystemExit(
                "INCONCLUSIVE   Only zero samples. Check the microphone and permissions."
            )
        if quiet:
            print("PASS   No speech trigger during the quiet check.")
            return b""
        if detected:
            raise SystemExit(
                "FAIL   Speech started but no turn reached the transcription input."
            )
        raise SystemExit(
            "FAIL   No speech detected. Check the selected input, permission and microphone level."
        )
    finally:
        if track.overflows:
            print(f"Input overflows: {track.overflows}")
        if channel.readyState == "open":
            channel.send("stop")
        await peer.close()
        for _ in range(50):
            if not active:
                break
            await asyncio.sleep(0.02)


def replay(pcm):
    import sounddevice as sd

    print("Playing the exact segment received at the transcription input.", flush=True)
    with sd.RawOutputStream(samplerate=16000, channels=1, dtype="int16") as speaker:
        speaker.write(pcm)


def inspect_segment(captured, args):
    if args.playback:
        replay(captured)
    if not args.transcribe:
        return
    from agno.voice.openai import OpenAISTT

    print("Transcribing the captured segment with OpenAI...", flush=True)
    started = time.monotonic()
    try:
        text = asyncio.run(asyncio.wait_for(OpenAISTT()(captured), timeout=30))
    except Exception as exc:
        raise SystemExit(f"Transcription failed ({type(exc).__name__}).") from None
    print(f"Transcription took {time.monotonic() - started:.2f} s")
    if not text.strip():
        raise SystemExit("No words recognized in this segment.")
    print(f"Transcript: {text.strip()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--list", action="store_true", help="List microphone device IDs"
    )
    inputs.add_argument(
        "--device", type=int, help="Input device ID (default: system input)"
    )
    inputs.add_argument(
        "--wav",
        type=Path,
        help="Use a mono 16-bit PCM speech file instead of the microphone",
    )
    parser.add_argument(
        "--seconds", type=int, default=15, help="Input timeout in seconds"
    )
    parser.add_argument(
        "--debug", action="store_true", help="Show WebRTC and detection milestones"
    )
    parser.add_argument(
        "--quiet", action="store_true", help="Stay silent and check for false triggers"
    )
    parser.add_argument(
        "--playback",
        action="store_true",
        help="Replay the detected audio locally after capture stops",
    )
    parser.add_argument(
        "--transcribe",
        action="store_true",
        help="Send one captured segment to OpenAI and print the transcript",
    )
    args = parser.parse_args()
    if args.quiet and (args.playback or args.transcribe):
        parser.error("--quiet cannot be combined with --playback or --transcribe")
    if args.transcribe and not args.list:
        if not os.getenv("OPENAI_API_KEY"):
            from dotenv import dotenv_values

            key = dotenv_values(".env").get("OPENAI_API_KEY")
            if not key:
                parser.error(
                    "Set OPENAI_API_KEY in your environment or .env for --transcribe."
                )
            os.environ["OPENAI_API_KEY"] = key
        print("One detected segment will be sent to OpenAI for transcription.")
    if args.seconds < 1:
        parser.error("--seconds must be positive")

    if args.debug:
        logging.getLogger("agno.voice").setLevel(logging.DEBUG)
    if args.wav:
        with wave.open(str(args.wav), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2:
                parser.error("Use a mono 16-bit PCM WAV file.")
            print("Using WAV input.")
            captured = asyncio.run(
                check(
                    InputTrack(source, source.getframerate(), True),
                    args.seconds,
                    args.quiet,
                )
            )
        inspect_segment(captured, args)
        return

    import sounddevice as sd

    if args.list:
        for index, info in enumerate(sd.query_devices()):
            if info["max_input_channels"]:
                suffix = " (default)" if index == sd.default.device[0] else ""
                print(f"{index}  {info['name']}{suffix}")
        return
    try:
        device = sd.query_devices(args.device, "input")
        rate = int(device["default_samplerate"])
        print(f"Input: {device['name']} at {rate} Hz. No audio is saved locally.")
        stream = sd.RawInputStream(
            device=args.device,
            samplerate=rate,
            channels=1,
            dtype="int16",
            blocksize=rate // 50,
        )
        try:
            captured = asyncio.run(
                check(InputTrack(stream, rate, False), args.seconds, args.quiet)
            )
        finally:
            stream.close()
        inspect_segment(captured, args)
    except sd.PortAudioError as exc:
        raise SystemExit(
            f"Cannot open microphone. Check permissions or use --list. {exc}"
        ) from exc


if __name__ == "__main__":
    main()
