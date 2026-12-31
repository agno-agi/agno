"""Validate a film review and print its rating, strengths and weaknesses."""

from agno.agent import Agent
from agno.models.google import Gemini
from pydantic import BaseModel, Field


class MovieReview(BaseModel):
    title: str
    year: int
    rating: float = Field(ge=0, le=10)
    genre: str
    pros: list[str]
    cons: list[str]
    verdict: str = Field(description="One-sentence verdict")


critic_agent = Agent(
    name="Movie Critic",
    model=Gemini(id="gemini-3.1-pro-preview"),
    output_schema=MovieReview,
)

if __name__ == "__main__":
    run = critic_agent.run("Review the movie Inception without revealing the ending.")
    run.raise_for_status()
    review = run.content
    if not isinstance(review, MovieReview):
        raise RuntimeError("Expected a movie review.")

    print(f"{review.title} ({review.year}) · {review.genre} · {review.rating}/10")
    print("Strengths", *review.pros, sep="\n")
    print("Weaknesses", *review.cons, sep="\n")
    print(review.verdict)
