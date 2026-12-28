"""Talk to Super Agent and delegate to a text-only Trip Planners team."""

from os import getenv
from typing import Optional

from _trip_planners import build_trip_planners
from _voice_demo import demo_db, serve
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.tools.websearch import WebSearchTools
from agno.voice import VoiceConfig


def manager_voice(mode: str) -> Optional[VoiceConfig]:
    if mode == "realtime":
        from agno.voice.realtime import OpenAIRealtime

        return VoiceConfig(realtime=OpenAIRealtime())
    if mode == "gemini":
        from agno.voice.realtime import GeminiRealtime

        return VoiceConfig(realtime=GeminiRealtime())
    if mode in {"stt", "tts", "cascade"}:
        from agno.voice.openai import OpenAISTT, OpenAITTS

        return VoiceConfig(
            stt=OpenAISTT() if mode != "tts" else None,
            tts=OpenAITTS() if mode != "stt" else None,
        )
    if mode == "off":
        return None
    raise ValueError(
        "Choose realtime, gemini, cascade, stt, tts or off for SUPER_AGENT_VOICE"
    )


mode = getenv("SUPER_AGENT_VOICE", "realtime")
db = demo_db("voice")
manager = OSManager(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    access_docs=False,
    tools=[WebSearchTools()],
    voice=manager_voice(mode),
)
agent_os = AgentOS(
    id="voice-demo",
    manager=manager,
    teams=[build_trip_planners(db)],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    assert agent_os.manager is not None
    serve(agent_os, agent_os.manager, mode="realtime" if mode == "gemini" else mode)
