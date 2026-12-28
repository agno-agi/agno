"""Type a message and hear the reply without opening the microphone."""

from _voice_demo import demo_db, serve
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.voice import VoiceConfig
from agno.voice.openai import OpenAITTS

db = demo_db("voice_tts")
agent = Agent(
    id="spoken-replies",
    name="Spoken Replies",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions="Answer conversationally in a few sentences.",
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(tts=OpenAITTS(voice="marin")),
)

agent_os = AgentOS(
    id="voice-tts",
    agents=[agent],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, agent, mode="tts")
