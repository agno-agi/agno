"""
IteraCompute Structured Output
==============================

Return a typed Pydantic object using an IteraCompute model.
"""

from typing import List

from agno.agent import Agent
from agno.models.iteracompute import IteraCompute
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    setting: str = Field(..., description="Setting for the movie.")
    ending: str = Field(..., description="Ending of the movie.")
    genre: str = Field(..., description="Genre of the movie.")
    name: str = Field(..., description="Title of the movie.")
    characters: List[str] = Field(..., description="Characters in the movie.")
    storyline: str = Field(..., description="Three-sentence storyline.")


agent = Agent(
    model=IteraCompute(id="z-ai/glm-5.3"),
    description="You help people write movie scripts.",
    output_schema=MovieScript,
)

if __name__ == "__main__":
    agent.print_response("Write a movie script set in New York.")
