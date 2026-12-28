import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager
from agno.os.scopes import check_route_scopes, get_default_scope_mappings, get_required_scopes_for_route
from agno.team import Team
from agno.voice import VoiceConfig, voice_turn


class Echo(Model):
    def invoke(self, messages, **kwargs):
        return ModelResponse(role="assistant", content="Hello.", response_usage=MessageMetrics())

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


async def speak(text):
    assert text == "Hello."
    yield b"\x00\x10" * 480


@pytest.fixture
def agent(tmp_path):
    return Agent(
        id="echo",
        model=Echo(id="echo", provider="test"),
        db=SqliteDb(db_file=str(tmp_path / "db.sqlite")),
        voice=VoiceConfig(AsyncMock(return_value="hello"), speak),
        telemetry=False,
    )


def _team(agent):
    return Team(
        id="voice-team",
        name="Voice Team",
        members=[Agent(name="Member")],
        model=agent.model,
        db=agent.db,
        voice=agent.voice,
        telemetry=False,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_turns(agent, kind):
    if kind == "team":
        agent = _team(agent)
    ids = set()
    for _ in range(2):
        events = [e async for e in voice_turn(agent, b"pcm", user_id="alice", session_id="s")]
        assert [e.type for e in events] == ["transcript", "text", "audio", "done"]
        ids.add(events[0].run_id)
    assert {r.run_id for r in (await agent.aget_session("s", user_id="alice")).runs} == ids
    assert len(ids) == 2
    assert "voice" not in agent.to_dict()
    assert Agent().voice is None


@pytest.mark.asyncio
async def test_interrupt(agent):
    closed = asyncio.Event()

    async def long_speech(text):
        try:
            yield bytes(960)
            await asyncio.Event().wait()
        finally:
            closed.set()

    agent.voice = VoiceConfig(agent.voice.stt, long_speech)
    agent.acancel_run = AsyncMock()
    stream = voice_turn(agent, b"pcm", user_id="alice", session_id="s")
    async for event in stream:
        if event.type == "audio":
            await stream.aclose()
            break
    assert closed.is_set()
    agent.acancel_run.assert_not_awaited()


def test_access(agent):
    agent.run("start", session_id="s", user_id="alice")
    app = AgentOS(agents=[agent, Agent(id="text", model=Echo(id="echo", provider="test"))]).get_app()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.user_id = request.headers.get("test-user")
        return await call_next(request)

    path = "/agents/echo/voice"
    assert get_required_scopes_for_route(get_default_scope_mappings(), "POST", path) == ["agents:run"]
    assert check_route_scopes(["agents:echo:run"], get_default_scope_mappings(), "POST", path).allowed
    assert not check_route_scopes(["agents:other:run"], get_default_scope_mappings(), "POST", path).allowed
    offer = {"session_id": "s", "sdp": "bad", "user_id": "alice"}
    with TestClient(app) as client:
        assert {a["id"]: a.get("voice_enabled", False) for a in client.get("/agents").json()} == {
            "echo": True,
            "text": False,
        }
        assert client.post(path, json=offer).status_code == 401
        assert client.post(path, json=offer, headers={"test-user": "bob"}).status_code == 404
        assert client.post("/agents/text/voice", json=offer, headers={"test-user": "alice"}).status_code == 404
        assert client.post(path, json=offer, headers={"test-user": "alice"}).status_code in (400, 503)


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["silence", "commit", "gap", "noise_during_request", "stt", "tts"])
async def test_loopback(agent, endpoint, monkeypatch):
    rtc = pytest.importorskip("aiortc")
    pytest.importorskip("webrtcvad")
    import json
    from array import array
    from random import Random

    import httpx

    from agno.voice.webrtc import _sessions

    class Microphone(rtc.AudioStreamTrack):
        frames = 0
        stalled = False
        noise = Random(123)

        async def recv(self):
            if self.stalled:
                await asyncio.Event().wait()
            frame = await super().recv()
            if self.frames:
                # Vary the envelope like syllables instead of sending stationary noise.
                samples = memoryview(self.noise.randbytes(320)).cast("h")
                scale = 1 if self.frames % 8 < 4 else 4
                frame.planes[0].update(array("h", (sample // scale for sample in samples)).tobytes())
                self.frames -= 1
            return frame

    if endpoint == "noise_during_request":
        original = Echo.ainvoke_stream

        async def model_with_background_sound(self, *args, **kwargs):
            mic.frames = 35
            await asyncio.sleep(1.0)
            async for chunk in original(self, *args, **kwargs):
                yield chunk

        monkeypatch.setattr(Echo, "ainvoke_stream", model_with_background_sound)

    pc = rtc.RTCPeerConnection(rtc.RTCConfiguration(iceServers=[]))
    mic = Microphone()
    if endpoint == "tts":
        agent.voice = VoiceConfig(tts=speak)
        pc.addTransceiver("audio", direction="recvonly")
    elif endpoint == "stt":
        agent.voice = VoiceConfig(stt=agent.voice.stt)
        pc.addTransceiver(mic, direction="sendonly")
    else:
        pc.addTrack(mic)
    ch = pc.createDataChannel("voice")
    events = asyncio.Queue()
    ch.on("message", lambda data: events.put_nowait(json.loads(data)))
    app = AgentOS(agents=[agent], db=agent.db).get_app()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.user_id = "alice"
        return await call_next(request)

    try:
        await pc.setLocalDescription(await pc.createOffer())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/sessions", params={"type": "agent", "db_id": agent.db.id}, json={"agent_id": agent.id}
            )
            assert created.status_code == 201
            session_id = created.json()["session_id"]
            assert not (await agent.aget_session(session_id, user_id="alice")).runs
            response = await client.post(
                "/agents/echo/voice", json={"session_id": session_id, "sdp": pc.localDescription.sdp}
            )
            assert response.status_code == 200
            answer = response.json()
        await pc.setRemoteDescription(rtc.RTCSessionDescription(**answer))
        assert (await asyncio.wait_for(events.get(), 5))["type"] == "listening"
        for method in ("silence", endpoint):
            if endpoint == "tts":
                ch.send("text:hello")
                for kind in ("processing", "transcript", "text", "speaking", "done"):
                    assert (await asyncio.wait_for(events.get(), 4))["type"] == kind
                continue
            mic.frames = 25
            speech = await asyncio.wait_for(events.get(), 4)
            assert speech["type"] == "speech"
            if method == "commit":
                mic.frames = 0
                ch.send("commit:" + speech["turn_id"])
                ch.send("commit:" + speech["turn_id"])
            elif method == "gap":
                mic.stalled = True
            deadline = 0.5 if method == "commit" else 2
            assert (await asyncio.wait_for(events.get(), deadline))["type"] == "processing"
            for kind in (
                ("transcript", "text", "done") if endpoint == "stt" else ("transcript", "text", "speaking", "done")
            ):
                assert (await asyncio.wait_for(events.get(), 4))["type"] == kind

        async def receive_audio():
            track = pc.getReceivers()[0].track
            while True:
                frame = await track.recv()
                samples = memoryview(frame.planes[0]).cast("h")[: frame.samples * 2]
                if max(samples) > 100:
                    return

        if endpoint != "stt":
            await asyncio.wait_for(receive_audio(), 3)
        ch.send("stop")
        for _ in range(100):
            if not _sessions:
                break
            await asyncio.sleep(0.02)
        assert not _sessions
        assert len((await agent.aget_session(session_id, user_id="alice")).runs) == 2
    finally:
        await pc.close()


@pytest.mark.asyncio
async def test_silence_and_provider_failure_do_not_start_runs(agent):
    stt = AsyncMock(side_effect=[" ", RuntimeError("unavailable")])
    agent.voice = VoiceConfig(stt, speak)
    events = [e async for e in voice_turn(agent, b"pcm", user_id="alice", session_id="s")]
    assert [e.type for e in events] == ["done"]
    with pytest.raises(RuntimeError, match="unavailable"):
        await voice_turn(agent, b"pcm", user_id="alice", session_id="s").__anext__()
    assert await agent.aget_session("s", user_id="alice") is None


@pytest.mark.asyncio
async def test_openai_audio_formats(monkeypatch):
    import httpx

    openai = pytest.importorskip("openai")
    from agno.voice.openai import OpenAISTT, OpenAITTS

    def reply(request):
        if request.url.path.endswith("/transcriptions"):
            assert b"RIFF" in request.content
            assert b"speech.wav" in request.content
            return httpx.Response(200, json={"text": "hello"})
        assert request.url.path.endswith("/speech")
        assert b'"pcm"' in request.content
        return httpx.Response(200, content=bytes(1200), headers={"content-type": "audio/pcm"})

    client = openai.AsyncOpenAI
    monkeypatch.setattr(
        openai,
        "AsyncOpenAI",
        lambda: client(
            api_key="test",
            base_url="https://test.invalid/v1",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(reply)),
        ),
    )
    assert await OpenAISTT()(bytes(32000)) == "hello"
    assert [len(chunk) async for chunk in OpenAITTS()("hello")] == [960, 240]


def test_background_noise_and_clicks_do_not_hold_turn_open():
    pytest.importorskip("aiortc")
    pytest.importorskip("webrtcvad")
    from unittest.mock import Mock

    from agno.voice.webrtc import _Detector

    detector = _Detector()
    detector.vad = Mock()
    detector.vad.is_speech.return_value = True
    loud = b"\x00\x10" * 320
    quiet = b"\x40\x00" * 320
    syllable = [loud, b"\x00\x06" * 320] * 3
    assert [detector.feed(frame) for frame in syllable] == [None] * 5 + ["start"]
    for i in range(29):
        assert detector.feed(loud if i in (8, 22) else quiet) is None
    assert isinstance(detector.feed(quiet), bytes)
    assert not detector.frames


@pytest.mark.parametrize("amplitude", [70, 300, 1200, 3000, 18000])
def test_constant_background_noise_does_not_start_a_turn(amplitude):
    pytest.importorskip("aiortc")
    pytest.importorskip("webrtcvad")
    from array import array
    from random import Random

    from agno.voice.webrtc import _Detector

    detector = _Detector()
    random = Random(48)
    for _ in range(150):
        noise = array("h", (random.randint(-amplitude, amplitude) for _ in range(320)))
        assert detector.feed(noise.tobytes()) is None


@pytest.mark.asyncio
async def test_cancellation_during_model_request_does_not_register_a_second_intent(agent, monkeypatch):
    from agno.run.cancel import aget_active_runs

    waiting = asyncio.Event()

    async def slow_model(*args, **kwargs):
        waiting.set()
        await asyncio.Event().wait()
        yield ModelResponse(content="unreachable")

    monkeypatch.setattr(Echo, "ainvoke_stream", slow_model)
    stream = voice_turn(agent, b"pcm", user_id="alice", session_id="s")
    transcript = await stream.__anext__()

    async def consume():
        async for _ in stream:
            pass

    task = asyncio.create_task(consume())
    await asyncio.wait_for(waiting.wait(), 3)
    assert transcript.run_id in await aget_active_runs()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert transcript.run_id not in await aget_active_runs()


def test_invalid_config():
    with pytest.raises(ValueError):
        VoiceConfig()
    with pytest.raises(ValueError):
        VoiceConfig(tts=speak, realtime=object())


@pytest.mark.asyncio
async def test_ordered_lookahead(agent, monkeypatch):
    first = "The first **sentence** says that pi is about 3.14 and links to [Agno](https://agno.com)."
    second = "Another sentence."

    async def content(*args, **kwargs):
        yield ModelResponse(role="assistant", content=first + " " + second, response_usage=MessageMetrics())

    monkeypatch.setattr(Echo, "ainvoke_stream", content)
    ready = asyncio.Event()

    async def synth(text):
        if text == second:
            ready.set()
            yield b"second"
        else:
            assert text == "The first sentence says that pi is about 3.14 and links to Agno."
            await asyncio.wait_for(ready.wait(), 1)
            yield b"first"

    agent.voice = VoiceConfig(tts=synth)
    events = [e async for e in voice_turn(agent, "hello", session_id="s", user_id="alice")]
    assert [e.audio for e in events if e.type == "audio"] == [b"first", b"second"]
    assert "".join(e.text for e in events if e.type == "text") == first + " " + second


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_realtime_tool_and_history(agent, monkeypatch, kind):
    if kind == "team":
        agent = _team(agent)
    import base64
    import json
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    openai = pytest.importorskip("openai")
    pytest.importorskip("av")
    from agno.voice.realtime import OpenAIRealtime

    def city() -> str:
        """Return the city."""
        return "Pune"

    delegate = kind == "team"
    if delegate:
        agent.members[0].id = "helper"
        agent.show_members_responses = True
    else:
        agent.tools = [city]
    agent.add_history_to_context = True
    agent.voice = VoiceConfig(realtime=OpenAIRealtime())
    requests = []
    closed = []
    audio = b"\x00\x01" * 480

    @asynccontextmanager
    async def connect(model):
        incoming = [
            {"type": "session.updated"},
            {
                "type": "conversation.item.input_audio_transcription.completed",
                "transcript": "where",
                "item_id": "item_1",
            },
        ]

        async def send_raw(raw):
            msg = json.loads(raw)
            if msg["type"] == "input_audio_buffer.append":
                assert len(base64.b64decode(msg["audio"])) == 48000
            if msg["type"] == "response.create":
                requests.append(msg["response"])
                if len(requests) == 1:
                    incoming.append(
                        {
                            "type": "response.output_item.done",
                            "item": {
                                "type": "function_call",
                                "name": "delegate_task_to_member" if delegate else "city",
                                "call_id": "call_1",
                                "arguments": json.dumps({"member_id": "helper", "task": "Greet me"})
                                if delegate
                                else "{}",
                            },
                        }
                    )
                else:
                    incoming.extend(
                        [
                            {"type": "response.output_audio.delta", "delta": base64.b64encode(audio).decode()},
                            {"type": "response.output_audio_transcript.delta", "delta": "Pune."},
                        ]
                    )
                incoming.append({"type": "response.done", "response": {"status": "completed"}})

        async def recv_bytes():
            return json.dumps(incoming.pop(0)).encode()

        try:
            yield SimpleNamespace(send_raw=send_raw, recv_bytes=recv_bytes)
        finally:
            closed.append(model)

    @asynccontextmanager
    async def client():
        yield SimpleNamespace(realtime=SimpleNamespace(connect=connect))

    monkeypatch.setattr(openai, "AsyncOpenAI", client)
    for _ in range(2):
        events = [e async for e in voice_turn(agent, bytes(32000), session_id="s", user_id="alice")]
        assert [e.audio for e in events if e.type == "audio"] == [audio]
        assert [e.text for e in events if e.type == "text"] == ["Pune."]
    assert len(closed) == 2
    tool_name = "delegate_task_to_member" if delegate else "city"
    assert any(tool["name"] == tool_name for tool in requests[0]["tools"])
    assert requests[0]["input"][-1] == {"type": "item_reference", "id": "item_1"}
    result = requests[1]["input"][-1]
    assert result["type"] == "function_call_output" and result["call_id"] == "call_1"
    assert ("Hello." if delegate else "Pune") in result["output"]
    assert "Pune." in json.dumps(requests[2]["input"])
    assert isinstance(agent.model, Echo)
    session = await agent.aget_session("s", user_id="alice")
    replies = [run for run in session.runs if not run.parent_run_id]
    assert len(replies) == 2
    assert all(run.content == "Pune." and not run.response_audio for run in replies)
    if delegate:
        assert [run.content for run in session.runs if run.parent_run_id] == ["Hello."]


@pytest.mark.asyncio
async def test_playback_buffers_then_drains_short_tail():
    pytest.importorskip("aiortc")
    pytest.importorskip("webrtcvad")
    from agno.voice.webrtc import _Playback

    track = _Playback()
    frame = b"\x10\x01" * 480
    for _ in range(5):
        track.queue.put_nowait(frame)
    assert not any(bytes((await track.recv()).planes[0]))
    track.queue.put_nowait(frame)
    for _ in range(6):
        assert bytes((await track.recv()).planes[0]) == frame
    await track.recv()
    assert track.underruns == 1 and track.gap_frames == 1
    track.queue.put_nowait(frame)
    track.finished = True
    assert bytes((await track.recv()).planes[0]) == frame
    track.reset()
    assert track.underruns == 0 and not track.playing


@pytest.mark.asyncio
async def test_provider_client_reused_and_closed(agent, monkeypatch):
    from contextlib import asynccontextmanager

    openai = pytest.importorskip("openai")
    from agno.voice.base import _client_scope

    calls = []

    @asynccontextmanager
    async def client():
        calls.append("open")
        try:
            yield object()
        finally:
            calls.append("close")

    monkeypatch.setattr(openai, "AsyncOpenAI", client)
    async with _client_scope() as outer:
        async with _client_scope() as inner:
            assert await outer(openai.AsyncOpenAI) is await inner(openai.AsyncOpenAI)
        assert calls == ["open"]
    assert calls == ["open", "close"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["setup", "playback", "burst"])
async def test_realtime_connection_recovery(agent, monkeypatch, failure):
    import base64
    import json
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    openai = pytest.importorskip("openai")
    pytest.importorskip("av")
    pytest.importorskip("websockets")
    from agno.voice.realtime import OpenAIRealtime
    from agno.voice.session import _VoiceTurnError

    agent.voice = VoiceConfig(realtime=OpenAIRealtime())
    connections = []
    requests = []
    drained = asyncio.Event()
    chunk = base64.b64encode(bytes(960)).decode()
    count = 250 if failure == "burst" else 1

    @asynccontextmanager
    async def connect(model):
        connections.append(model)
        if failure == "setup" and len(connections) == 1:
            raise asyncio.TimeoutError
        responses = [
            {"type": "session.updated"},
            {
                "type": "conversation.item.input_audio_transcription.completed",
                "transcript": "hello",
                "item_id": "item1",
            },
            *[{"type": "response.output_audio.delta", "delta": chunk}] * count,
            {"type": "response.output_audio_transcript.delta", "delta": "Hello."},
            {"type": "response.done", "response": {"status": "completed"}},
        ]

        async def send_raw(raw):
            if json.loads(raw)["type"] == "response.create":
                requests.append(raw)

        async def recv_bytes():
            msg = responses.pop(0)
            if msg["type"] == "response.done":
                if failure == "playback" and len(connections) == 1:
                    raise asyncio.TimeoutError
                drained.set()
            return json.dumps(msg).encode()

        yield SimpleNamespace(send_raw=send_raw, recv_bytes=recv_bytes)

    @asynccontextmanager
    async def client():
        yield SimpleNamespace(realtime=SimpleNamespace(connect=connect))

    monkeypatch.setattr(openai, "AsyncOpenAI", client)
    if failure == "playback":
        with pytest.raises(_VoiceTurnError, match="realtime_connection"):
            async for _ in voice_turn(agent, bytes(32000), session_id="s", user_id="alice"):
                pass
        assert len(requests) == len(connections) == 1
    frames = 0
    async for event in voice_turn(agent, bytes(32000), session_id="s", user_id="alice"):
        if event.type == "audio":
            frames += 1
            if frames == 1:
                # Freeze playback until every provider frame has been read.
                await asyncio.wait_for(drained.wait(), 2)
    assert frames == count
    assert len(requests) == (2 if failure == "playback" else 1)
    assert len(connections) == (1 if failure == "burst" else 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team", "manager"])
async def test_live_realtime_call(agent, monkeypatch, kind):
    """Continuous input, interruption, manual commit and reconnect on the same peer."""
    import base64
    import json
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    rtc = pytest.importorskip("aiortc")
    openai = pytest.importorskip("openai")
    pytest.importorskip("webrtcvad")
    pytest.importorskip("websockets")
    from agno.voice.realtime import OpenAIRealtime
    from agno.voice.webrtc import _answer

    if kind == "manager":
        agent = AgentOS(
            db=agent.db,
            manager=OSManager(model=agent.model, access_docs=False, voice=VoiceConfig(realtime=OpenAIRealtime())),
            goals=False,
        ).manager
        assert isinstance(agent.voice.realtime, OpenAIRealtime)
    else:
        if kind == "team":
            agent = _team(agent)
        agent.voice = VoiceConfig(realtime=OpenAIRealtime())
    incoming = asyncio.Queue()
    outgoing = asyncio.Queue()
    frames = asyncio.Queue()
    browser = asyncio.Queue()
    sockets = []
    closed = []

    def push(kind, **fields):
        incoming.put_nowait({"type": kind, **fields})

    async def take(q, kind):
        event = await asyncio.wait_for(q.get(), 4)
        assert event["type"] == kind, event
        return event

    @asynccontextmanager
    async def connect(model):
        sockets.append(model)

        async def send_raw(raw):
            event = json.loads(raw)
            if event["type"] == "session.update":
                vad = event["session"]["audio"]["input"]["turn_detection"]
                assert vad["type"] == "server_vad" and not vad["create_response"]
                push("session.updated")
            elif event["type"] == "input_audio_buffer.append":
                frames.put_nowait(base64.b64decode(event["audio"]))
            else:
                outgoing.put_nowait(event)

        async def recv_bytes():
            event = await incoming.get()
            if event is None:
                raise ConnectionResetError()
            return json.dumps(event).encode()

        try:
            yield SimpleNamespace(send_raw=send_raw, recv_bytes=recv_bytes)
        finally:
            closed.append(model)

    @asynccontextmanager
    async def client():
        yield SimpleNamespace(realtime=SimpleNamespace(connect=connect))

    monkeypatch.setattr(openai, "AsyncOpenAI", client)
    pc = rtc.RTCPeerConnection(rtc.RTCConfiguration(iceServers=[]))
    pc.addTrack(rtc.AudioStreamTrack())
    ch = pc.createDataChannel("voice")
    ch.on("message", lambda msg: browser.put_nowait(json.loads(msg)))
    active = {"s"}
    try:
        await pc.setLocalDescription(await pc.createOffer())
        answer = await _answer(pc.localDescription.sdp, agent, "s", "alice", {}, active)
        await pc.setRemoteDescription(rtc.RTCSessionDescription(**answer))
        await take(browser, "listening")
        assert len(await asyncio.wait_for(frames.get(), 3)) == 960
        push("input_audio_buffer.speech_started", item_id="bad")
        await take(browser, "speech")
        push("input_audio_buffer.committed", item_id="bad")
        push("conversation.item.input_audio_transcription.completed", item_id="bad", transcript="hello")
        await take(browser, "processing")
        await take(browser, "transcript")
        rejected = await take(outgoing, "response.create")
        push("error", error={"code": "invalid_value", "event_id": rejected["event_id"]})
        assert (await take(browser, "turn_error"))["code"] == "request_rejected"
        assert (await take(outgoing, "conversation.item.delete"))["item_id"] == "bad"
        for index in range(3):
            item = f"item{index}"
            rid = f"r{index}"
            push("input_audio_buffer.speech_started", item_id=item)
            speech = await take(browser, "speech")
            if index == 1:
                # Cancellation must happen before commit or transcription.
                assert (await take(outgoing, "response.cancel"))["response_id"] == "r0"
                assert (await take(outgoing, "conversation.item.delete"))["item_id"] == "item0"
            if index == 2:
                ch.send("commit:" + speech["turn_id"])
                await take(outgoing, "input_audio_buffer.commit")
            push("input_audio_buffer.committed", item_id=item)
            push("conversation.item.input_audio_transcription.completed", item_id=item, transcript="hello")
            await take(browser, "processing")
            await take(browser, "transcript")
            request = (await take(outgoing, "response.create"))["response"]
            assert request["input"][-1]["id"] == item
            push("response.created", response={"id": rid, "metadata": request["metadata"]})
            if index == 1:
                push("response.output_audio_transcript.delta", response_id="r0", delta="stale")
                push("response.done", response={"id": "r0", "status": "cancelled"})
            push("response.output_audio_transcript.delta", response_id=rid, delta="hi")
            push("response.output_audio.delta", response_id=rid, delta=base64.b64encode(bytes(960 * 8)).decode())
            assert (await take(browser, "text"))["text"] == "hi"
            await take(browser, "speaking")
            if index == 0:
                while not frames.empty():
                    frames.get_nowait()
                assert len(await asyncio.wait_for(frames.get(), 1)) == 960
                continue
            push("response.done", response={"id": rid, "status": "completed"})
            await take(browser, "done")
            assert (await take(outgoing, "conversation.item.delete"))["item_id"] == item
            if index == 1:
                assert len(sockets) == 1
                incoming.put_nowait(None)
                await take(browser, "reconnecting")
                await take(browser, "listening")
        assert len(sockets) == 2
    finally:
        await pc.close()
        for _ in range(100):
            if not active:
                break
            await asyncio.sleep(0.02)
        assert not active and sockets == closed


@pytest.mark.asyncio
async def test_gemini_live_tools_audio_and_history(agent, monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    types = pytest.importorskip("google.genai.types")
    from agno.voice import RealtimeVoice, Voice
    from agno.voice.realtime import GeminiRealtime, OpenAIRealtime

    def city() -> str:
        """Get the current city."""
        return "Pune"

    assert issubclass(GeminiRealtime, RealtimeVoice) and issubclass(OpenAIRealtime, Voice)
    assert VoiceConfig(realtime=OpenAIRealtime()).continuous_input
    agent.voice = VoiceConfig(realtime=GeminiRealtime())
    assert not agent.voice.continuous_input
    agent.tools = [city]
    agent.add_history_to_context = True
    pcm = bytes(6400)
    received = []
    sessions = []
    closed = []
    histories = []
    results = []

    async def transcribe(model, contents, config):
        assert contents[0].inline_data.data.startswith(b"RIFF")
        return SimpleNamespace(text="where")

    @asynccontextmanager
    async def connect(model, config):
        settings = types.LiveConnectConfig.model_validate(config)
        assert settings.tools[0].function_declarations[0].name == "city"
        assert settings.realtime_input_config.automatic_activity_detection.disabled
        sessions.append(model)

        async def send_realtime_input(**kw):
            if "audio" in kw:
                received.append(types.Blob.model_validate(kw["audio"]).data)

        async def send_client_content(turns, turn_complete):
            histories.append(turns)

        async def send_tool_response(function_responses):
            results.extend(types.FunctionResponse.model_validate(v) for v in function_responses)

        async def receive():
            if not results:
                yield types.LiveServerMessage(
                    tool_call={"function_calls": [{"id": "call1", "name": "city", "args": {}}]}
                )
            else:
                yield types.LiveServerMessage(
                    server_content={
                        "model_turn": {
                            "parts": [{"inline_data": {"data": b"\x01\x02" * 480, "mime_type": "audio/pcm;rate=24000"}}]
                        },
                        "output_transcription": {"text": "Pune."},
                        "turn_complete": True,
                    }
                )

        try:
            yield SimpleNamespace(
                send_realtime_input=send_realtime_input,
                send_client_content=send_client_content,
                send_tool_response=send_tool_response,
                receive=receive,
            )
        finally:
            closed.append(model)

    @asynccontextmanager
    async def client():
        yield SimpleNamespace(
            live=SimpleNamespace(connect=connect), models=SimpleNamespace(generate_content=transcribe)
        )

    monkeypatch.setattr("agno.voice.realtime.gemini._google_client", client)
    for _ in range(2):
        events = [e async for e in voice_turn(agent, pcm, session_id="s", user_id="alice")]
        assert [e.text for e in events if e.type == "text"] == ["Pune."]
        assert [e.audio for e in events if e.type == "audio"] == [b"\x01\x02" * 480]
    assert results[0].id == "call1" and results[0].name == "city" and results[0].response == {"result": "Pune"}
    assert b"".join(received) == pcm * 2
    assert len(sessions) == 2 and closed == sessions
    assert histories[0][-1] == {"role": "model", "parts": [{"text": "Pune."}]}
    assert isinstance(agent.model, Echo)


def test_team_voice_access(agent):
    from agno.voice.realtime import OpenAIRealtime

    team = _team(agent)
    os = AgentOS(
        teams=[team],
        db=agent.db,
        manager=OSManager(model=agent.model, access_docs=False, voice=VoiceConfig(realtime=OpenAIRealtime())),
        goals=False,
    )
    app = os.get_app()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.user_id = request.headers.get("test-user")
        return await call_next(request)

    with TestClient(app) as client:
        alice = {"test-user": "alice"}
        modes = {t["id"]: t.get("voice_mode") for t in client.get("/teams", headers=alice).json()}
        assert modes[team.id] == "cascade"
        assert modes[os.manager.id] == "realtime"
        for target in (team, os.manager):
            path = f"/teams/{target.id}/voice"
            scopes = get_default_scope_mappings()
            assert get_required_scopes_for_route(scopes, "POST", path) == ["teams:run"]
            assert check_route_scopes([f"teams:{target.id}:run"], scopes, "POST", path).allowed
            assert not check_route_scopes(["agents:run", "teams:other:run"], scopes, "POST", path).allowed
            created = client.post(
                "/sessions", params={"type": "team", "db_id": agent.db.id}, json={"team_id": target.id}, headers=alice
            )
            offer = {"session_id": created.json()["session_id"], "sdp": "bad"}
            assert client.post(path, json=offer).status_code == 401
            assert client.post(path, json=offer, headers={"test-user": "bob"}).status_code == 404
            other = team if target is os.manager else os.manager
            assert client.post(f"/teams/{other.id}/voice", json=offer, headers=alice).status_code == 404
            assert client.post(path, json=offer, headers=alice).status_code in (400, 503)


def test_manager_voice_disabled_by_default(agent):
    config = OSManager(model=agent.model, access_docs=False)
    os = AgentOS(db=agent.db, manager=config, goals=False)
    assert config.voice is None and os.manager.voice is None
    with TestClient(os.get_app()) as client:
        manager = next(t for t in client.get("/teams").json() if t["id"] == os.manager.id)
        assert not manager.get("voice_enabled") and manager.get("voice_mode") is None


@pytest.mark.parametrize("value", [True, False])
def test_manager_voice_rejects_boolean(value):
    with pytest.raises(TypeError, match="VoiceConfig"):
        OSManager(voice=value)


def test_manager_voice_config(agent):
    config = OSManager(model=agent.model, access_docs=False, voice=agent.voice)
    os = AgentOS(db=agent.db, manager=config, goals=False)
    assert os.manager.voice is agent.voice


def test_realtime_replays_text_tool_ids_without_mutating_history():
    from agno.models.message import Message
    from agno.voice.realtime.openai import _OpenAIModel

    model = _OpenAIModel(id="realtime", provider="test")
    ids = ["fc_" + "a" * 49 + suffix for suffix in ("1", "2")] + ["call_current"]
    calls = [
        {"id": value, "type": "function", "function": {"name": "search_chat_history", "arguments": "{}"}}
        for value in ids
    ]
    messages = [Message(role="assistant", tool_calls=calls)]
    messages.extend(Message(role="tool", tool_call_id=value, content="result") for value in ids)
    items = model._request(messages, None, None)["response"]["input"]
    mapped = [item["call_id"] for item in items[:3]]
    assert len(set(mapped)) == 3 and all(len(value) <= 32 for value in mapped)
    assert mapped[-1] == ids[-1]
    assert [item["call_id"] for item in items[3:]] == mapped
    assert [call["id"] for call in messages[0].tool_calls] == ids
    assert [m.tool_call_id for m in messages[1:]] == ids


@pytest.mark.asyncio
async def test_realtime_progress_is_separate_from_tool_results():
    import base64
    import json

    from agno.voice.realtime.openai import _Live, _OpenAIModel

    socket = AsyncMock()
    live = _Live(socket, "test")
    model = _OpenAIModel(id="test", provider="test")
    model.live = live
    model.transcript = "Run the team"
    model.item_id = "mic"
    model.emit = AsyncMock()
    live.replies.put_nowait({"type": "response.output_audio.delta", "delta": base64.b64encode(b"pcm").decode()})
    live.replies.put_nowait({"type": "response.done", "response": {"status": "completed"}})
    await model._speak_progress("The team is still working.")
    model.emit.assert_awaited_once_with(b"pcm")
    request = json.loads(socket.send_raw.await_args.args[0])["response"]
    assert request["conversation"] == "none" and "tools" not in request
    assert request["input"][0]["content"][0]["text"] == "The team is still working."
    assert model.transcript == "Run the team"


def test_voice_config_discovery(agent):
    from agno.voice.openai import OpenAISTT, OpenAITTS
    from agno.voice.realtime import GeminiRealtime, OpenAIRealtime

    agent.voice = VoiceConfig(stt=OpenAISTT(model="input"), tts=OpenAITTS(model="output", voice="marin"))
    team = _team(agent)
    team.voice = VoiceConfig(realtime=GeminiRealtime(model="live", voice="Kore", transcription_model="speech"))
    manager = OSManager(model=agent.model, voice=VoiceConfig(realtime=OpenAIRealtime()), access_docs=False)
    os = AgentOS(
        agents=[agent, Agent(id="plain", model=agent.model)], teams=[team], manager=manager, db=agent.db, goals=False
    )
    with TestClient(os.get_app()) as client:
        config = client.get("/config").json()
        agents = {a["id"]: a for a in config["agents"]}
        teams = {t["id"]: t for t in config["teams"]}
        assert "voice" not in agents["plain"]
        assert agents["echo"]["model"]["id"] == "echo"
        assert (
            agents["echo"]["voice"]
            == client.get("/agents/echo").json()["voice"]
            == {
                "mode": "cascade",
                "continuous_input": False,
                "stt": {"provider": "OpenAI", "model": "input"},
                "tts": {"provider": "OpenAI", "model": "output", "voice": "marin"},
            }
        )
        assert (
            teams[team.id]["voice"]
            == client.get(f"/teams/{team.id}").json()["voice"]
            == {
                "mode": "realtime",
                "continuous_input": False,
                "realtime": {"provider": "Google", "model": "live", "voice": "Kore", "transcription_model": "speech"},
            }
        )
        assert teams[os.manager.id]["voice"]["continuous_input"] is True
        assert teams[os.manager.id]["voice"]["realtime"]["model"] == manager.voice.realtime.model


def test_voice_config_exposes_only_display_fields(agent):
    from agno.os.schema import AgentSummaryResponse

    class PrivateTranscriber:
        model = "custom-stt"
        api_key = "secret"
        client = object()

        async def __call__(self, pcm):
            return "hello"

    agent.voice = VoiceConfig(stt=PrivateTranscriber())
    summary = AgentSummaryResponse.from_agent(agent).model_dump(exclude_none=True)
    assert summary["voice"] == {"mode": "stt", "continuous_input": False, "stt": {"model": "custom-stt"}}
