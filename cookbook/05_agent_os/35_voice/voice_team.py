"""Talk to a trip planning team. Only the leader has a voice."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.team import Team
from agno.voice import VoiceConfig
from agno.voice.realtime import OpenAIRealtime


def build_voice_team(db: SqliteDb) -> Team:
    planner = Agent(
        name="Itinerary Planner",
        role="Plan a walkable itinerary with realistic time for each stop.",
        model=OpenAIResponses(id="gpt-5.6-luna"),
    )
    food_guide = Agent(
        name="Food Guide",
        role="Suggest local dishes that match the traveler's dietary preferences.",
        model=OpenAIResponses(id="gpt-5.6-luna"),
    )
    return Team(
        id="trip-planners",
        name="Trip Planners",
        members=[planner, food_guide],
        model=OpenAIResponses(id="gpt-5.6-luna"),
        instructions="Delegate itinerary and food questions to the appropriate specialists. Give a short, conversational summary.",
        db=db,
        add_history_to_context=True,
        voice=VoiceConfig(realtime=OpenAIRealtime(voice="marin")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    Path("tmp").mkdir(exist_ok=True)
    db = SqliteDb(db_file="tmp/voice.db")
    team = build_voice_team(db)
    os = AgentOS(
        teams=[team],
        db=db,
        authorization=True,
        cors_allowed_origins=["http://localhost:3000", "http://localhost:3001"],
    )
    app = os.get_app()
    if parser.parse_args().check:
        assert "/teams/{team_id}/voice" in app.openapi()["paths"]
        assert team.voice and team.voice.mode == "realtime"
        assert all(member.voice is None for member in team.members)
        print(
            "Trip Planners configured with a realtime leader and two text specialists."
        )
    else:
        os.serve(app=app)
