"""Dictate a message and receive a text reply."""

from _voice_demo import demo_db, serve
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.voice import VoiceConfig
from agno.voice.openai import OpenAISTT

db = demo_db("voice_stt")
agent = Agent(
    id="dictation",
    name="Dictation",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    add_history_to_context=True,
    voice=VoiceConfig(stt=OpenAISTT()),
)

agent_os = AgentOS(
    id="voice-stt",
    agents=[agent],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, agent, mode="stt")
