"""
BetterToken Structured Output
=============================

Cookbook example for `bettertoken/structured_output.py`.
"""

from agno.agent import Agent
from agno.models.bettertoken import BetterToken
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------


class MovieScript(BaseModel):
    setting: str = Field(..., description="Provide a setting for a movie.")
    ending: str = Field(..., description="Ending of the movie.")
    genre: str = Field(..., description="Genre of the movie.")
    name: str = Field(..., description="Give a name to this movie.")
    characters: list[str] = Field(..., description="Name of characters for this movie.")
    storyline: str = Field(..., description="3 sentence storyline for the movie.")


structured_output_agent = Agent(
    model=BetterToken(),
    description="You are a helpful assistant. Summarize the movie script based on the location in a JSON object.",
    output_schema=MovieScript,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    structured_output_agent.print_response("New York")
