"""Talk directly to OpenAI Realtime and use tools."""

from _voice_demo import current_time, demo_db, serve
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.tools.websearch import WebSearchTools
from agno.voice import VoiceConfig
from agno.voice.realtime import OpenAIRealtime

db = demo_db("voice_realtime")
agent = Agent(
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

agent_os = AgentOS(
    id="voice-realtime",
    agents=[agent],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, agent, mode="realtime")
