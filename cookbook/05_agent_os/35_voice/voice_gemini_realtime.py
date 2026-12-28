"""Talk to Gemini Live and use tools."""

from os import getenv

from _voice_demo import current_time, demo_db, serve
from agno.agent import Agent
from agno.models.google import Gemini
from agno.os import AgentOS
from agno.tools.websearch import WebSearchTools
from agno.voice import VoiceConfig
from agno.voice.realtime import GeminiRealtime

db = demo_db("voice_gemini_realtime")
agent = Agent(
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

agent_os = AgentOS(
    id="voice-gemini-realtime",
    agents=[agent],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, agent, mode="realtime")
