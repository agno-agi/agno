"""Compare a plain text response with a validated product review."""

from argparse import ArgumentParser
from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Review(BaseModel):
    product_id: str
    text: str = Field(min_length=1)


class ReviewSummary(BaseModel):
    sentiment: Literal["positive", "neutral", "negative"]
    summary: str = Field(description="The main point in one sentence")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plain", action="store_true", help="Use strings for both input and output."
    )
    args = parser.parse_args()
    review = Review(
        product_id="SKU-123", text="The bag is light and has just enough pockets."
    )
    if args.plain:
        agent = Agent(model="openai:gpt-6.1-terra")
        answer = agent.run(f"Summarize the sentiment of this review: {review.text}")
        answer.raise_for_status()
        print(answer.content)
    else:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            input_schema=Review,
            output_schema=ReviewSummary,
        )
        result = agent.run(input=review)
        result.raise_for_status()
        if not isinstance(result.content, ReviewSummary):
            raise RuntimeError("Expected a review summary.")
        print(review.product_id, result.content.sentiment)
        print(result.content.summary)
