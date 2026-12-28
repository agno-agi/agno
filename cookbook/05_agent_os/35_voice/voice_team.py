"""Talk to a trip planning team. Only the leader has a voice."""

from _trip_planners import build_trip_planners
from _voice_demo import demo_db, serve
from agno.os import AgentOS
from agno.voice import VoiceConfig
from agno.voice.realtime import OpenAIRealtime

db = demo_db("voice_team")
team = build_trip_planners(
    db, voice=VoiceConfig(realtime=OpenAIRealtime(voice="marin"))
)
agent_os = AgentOS(
    id="voice-team",
    teams=[team],
    db=db,
    authorization=True,
    cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
)

if __name__ == "__main__":
    serve(agent_os, team, mode="realtime")
