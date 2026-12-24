"""Use a parser model to turn a park itinerary into a typed trip plan."""

from agno.agent import Agent
from agno.team import Team
from pydantic import BaseModel, Field


class Trail(BaseModel):
    name: str
    difficulty: str


class TripPlan(BaseModel):
    park_name: str
    best_season: str
    recommended_trails: list[Trail]
    estimated_days: int = Field(ge=1, le=14)


planner = Agent(
    name="Planner",
    model="openai:gpt-6.1-terra",
    role="Suggest two short trails with difficulty levels and a realistic trip length.",
)
weather = Agent(
    name="Weather",
    model="openai:gpt-6.1-terra",
    role="Recommend a season based on typical weather at the park.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[planner, weather],
    instructions="Ask both members for suggestions and draft an itinerary.",
    parser_model="openai:gpt-5-mini",
    output_schema=TripPlan,
)

if __name__ == "__main__":
    result = team.run("Plan a first visit to Acadia National Park.")
    result.raise_for_status()
    plan = result.content
    if not isinstance(plan, TripPlan):
        raise ValueError("The parser could not turn the itinerary into a trip plan.")
    print(f"{plan.park_name} in {plan.best_season}, {plan.estimated_days} days")
    for trail in plan.recommended_trails:
        print(f"- {trail.name} ({trail.difficulty})")
