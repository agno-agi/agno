"""Trip Planners can speak directly or accept text delegations from Super Agent."""

from typing import Optional

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.team import Team
from agno.voice import VoiceConfig


def build_trip_planners(db: SqliteDb, voice: Optional[VoiceConfig] = None) -> Team:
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
        voice=voice,
    )
