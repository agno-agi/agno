"""Speak to an agent using separate transcription, chat and speech models."""

from _voice_demo import demo_db, serve
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.voice import VoiceConfig
from agno.voice.openai import OpenAISTT, OpenAITTS

db = demo_db("voice_agent")
agent = Agent(
    id="voice-assistant",
    name="Voice Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions="Keep spoken answers concise and conversational.",
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(stt=OpenAISTT(), tts=OpenAITTS()),
)

agent_os = AgentOS(
    id="voice-agent",
    agents=[agent],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, agent, mode="cascade")
