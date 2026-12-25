"""Parse a film review as a Pydantic model with Gemini Interactions."""

from agno.agent import Agent
from agno.models.google import GeminiInteractions
from pydantic import BaseModel, Field


class MovieReview(BaseModel):
    title: str = Field(description="The movie title")
    year: int = Field(description="Release year")
    genre: str = Field(description="Primary genre")
    rating: float = Field(description="Rating out of 10")
    summary: str = Field(description="Brief review summary")


if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
        output_schema=MovieReview,
    )
    response = agent.run("Write a review of The Matrix (1999)")
    response.raise_for_status()
    if not isinstance(response.content, MovieReview):
        raise ValueError("Expected a MovieReview from Gemini.")
    print(response.content.model_dump_json(indent=2))
