"""
UncensoredLabs Structured Output
================================

Cookbook example for UncensoredLabs returning Pydantic structured output.
"""

from typing import List

from pydantic import BaseModel, Field

from agno.agent import Agent
from agno.models.uncensoredlabs import UncensoredLabs


class MovieScript(BaseModel):
    setting: str = Field(..., description="Provide a vivid setting for a movie.")
    ending: str = Field(..., description="Ending of the movie.")
    genre: str = Field(..., description="Genre of the movie.")
    name: str = Field(..., description="Title for this movie.")
    characters: List[str] = Field(..., description="Names of characters for this movie.")
    storyline: str = Field(..., description="3 sentence storyline for the movie.")


agent = Agent(
    model=UncensoredLabs(id="deepseek-v4.1-flash-fast"),
    description="You write movie scripts.",
    output_schema=MovieScript,
)

if __name__ == "__main__":
    agent.print_response("New York")
