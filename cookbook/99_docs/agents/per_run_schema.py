"""Use the same agent for two tasks, each with its own response type."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel


class Sentiment(BaseModel):
    label: Literal["positive", "neutral", "negative"]


class Places(BaseModel):
    cities: list[str]


if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    text = "I enjoyed the train journey from Kyoto to Tokyo."

    sentiment = agent.run(f"Classify this review: {text}", output_schema=Sentiment)
    sentiment.raise_for_status()
    if not isinstance(sentiment.content, Sentiment):
        raise RuntimeError("Expected a sentiment label.")
    print("Sentiment:", sentiment.content.label)

    places = agent.run(f"List the cities in this review: {text}", output_schema=Places)
    places.raise_for_status()
    if not isinstance(places.content, Places):
        raise RuntimeError("Expected a list of cities.")
    print("Cities:", ", ".join(places.content.cities))
