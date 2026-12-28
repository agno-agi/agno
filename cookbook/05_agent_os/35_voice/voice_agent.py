"""Compare dictation, spoken replies, cascaded voice and OpenAI Realtime in AgentOS."""

import argparse
from datetime import datetime, timezone
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.websearch import WebSearchTools
from agno.voice import VoiceConfig
from agno.voice.openai import OpenAISTT, OpenAITTS
from agno.voice.realtime import GeminiRealtime, OpenAIRealtime
from voice_super_agent import build_manager
from voice_team import build_voice_team

Path("tmp").mkdir(exist_ok=True)
db = SqliteDb(db_file="tmp/voice.db")

agent = Agent(
    id="voice-assistant",
    name="Voice Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions="Keep spoken answers concise and conversational.",
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(stt=OpenAISTT(), tts=OpenAITTS()),
)

dictation = Agent(
    id="dictation",
    name="Dictation",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(stt=OpenAISTT()),
)

spoken = Agent(
    id="spoken-replies",
    name="Spoken Replies",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions="Answer conversationally in a few sentences.",
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(tts=OpenAITTS(voice="marin")),
)


def current_time() -> str:
    """Get the current time in UTC."""
    return datetime.now(timezone.utc).strftime("%H:%M UTC")


realtime = Agent(
    id="realtime-assistant",
    name="Realtime Assistant",
    # Typed chat uses the regular model. Voice turns use the audio model directly.
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions="Keep answers concise. Use current_time for time and web_search or search_news for current information.",
    tools=[current_time, WebSearchTools()],
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(realtime=OpenAIRealtime(model="gpt-realtime-2.1", voice="marin")),
)

agents = [agent, dictation, spoken, realtime]
if getenv("GOOGLE_API_KEY") or getenv("GEMINI_API_KEY"):
    from agno.models.google import Gemini

    gemini = Agent(
        id="gemini-realtime",
        name="Gemini Realtime",
        model=Gemini(
            id="gemini-3.7-flash",
            api_key=getenv("GOOGLE_API_KEY") or getenv("GEMINI_API_KEY"),
        ),
        instructions="Keep answers concise. Use current_time for time and web_search or search_news for current information.",
        tools=[current_time, WebSearchTools()],
        db=db,
        add_history_to_context=True,
        voice=VoiceConfig(realtime=GeminiRealtime()),
    )
    agents.append(gemini)

agent_os = AgentOS(
    id="voice-demo",
    agents=agents,
    teams=[build_voice_team(db)],
    manager=build_manager(),
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)
app = agent_os.get_app()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        import aiortc
        import webrtcvad
        import websockets
        from openai import AsyncOpenAI

        assert hasattr(AsyncOpenAI, "realtime")
        assert {
            a.voice.mode for a in (agent, dictation, spoken, realtime) if a.voice
        } == {"stt", "tts", "cascade", "realtime"}
        print(f"Four voice modes configured with websockets {websockets.__version__}")
        assert "/agents/{agent_id}/voice" in app.openapi()["paths"]
        print(
            f"Voice signaling configured with aiortc {aiortc.__version__} and VAD {webrtcvad.__version__}"
        )
    else:
        agent_os.serve(app=app)
