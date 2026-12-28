"""Configure Super Agent voice with SUPER_AGENT_VOICE. This demo opts into OpenAI Realtime."""

import argparse
from os import getenv
from pathlib import Path

from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.tools.websearch import WebSearchTools
from agno.voice import VoiceConfig
from agno.voice.openai import OpenAISTT, OpenAITTS
from agno.voice.realtime import GeminiRealtime, OpenAIRealtime


def build_manager() -> OSManager:
    model = OpenAIResponses(id="gpt-5.6-luna")
    mode = getenv("SUPER_AGENT_VOICE", "realtime")
    options = {
        "realtime": VoiceConfig(realtime=OpenAIRealtime()),
        "gemini": VoiceConfig(realtime=GeminiRealtime()),
        "cascade": VoiceConfig(stt=OpenAISTT(), tts=OpenAITTS()),
        "stt": VoiceConfig(stt=OpenAISTT()),
        "tts": VoiceConfig(tts=OpenAITTS()),
        "off": None,
    }
    if mode not in options:
        raise ValueError(
            "Choose realtime, gemini, cascade, stt, tts or off for SUPER_AGENT_VOICE"
        )
    return OSManager(
        model=model, access_docs=False, tools=[WebSearchTools()], voice=options[mode]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    Path("tmp").mkdir(exist_ok=True)
    manager = build_manager()
    os = AgentOS(
        manager=manager,
        db=SqliteDb(db_file="tmp/voice.db"),
        authorization=True,
        cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
    )
    app = os.get_app()
    if parser.parse_args().check:
        assert os._company_db is not None
        assert "/teams/{team_id}/voice" in app.openapi()["paths"]
        assert os.manager and os.manager.voice is manager.voice
        print("Super Agent voice", os.manager.voice.mode if os.manager.voice else "off")
    else:
        os.serve(app=app)
