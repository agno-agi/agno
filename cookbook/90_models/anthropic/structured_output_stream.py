"""Print a validated travel plan through the streaming interface.

Agno buffers the model response and validates it before showing the result.
"""

from pydantic import BaseModel


class TravelPlan(BaseModel):
    destination: str
    days: int
    activities: list[str]


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        output_schema=TravelPlan,
        instructions="Create a concise itinerary with one activity per day.",
    )
    agent.print_response("Plan a three-day trip to Kyoto.", stream=True)
