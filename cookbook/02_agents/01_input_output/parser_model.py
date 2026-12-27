"""Parse a written park guide into a typed trip plan with a second model."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class NationalParkAdventure(BaseModel):
    park_name: str
    signature_attractions: list[str] = Field(
        description="Places mentioned in the guide"
    )
    estimated_days: int = Field(ge=1, le=14)


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Write a short travel guide in prose. Include the park name and trip length.",
        output_schema=NationalParkAdventure,
        parser_model="openai:gpt-5-mini",
        parser_model_prompt="Extract the park, places and trip length from the guide. Use only details in the text.",
    )
    result = agent.run("Describe a two-day visit to Acadia National Park.")
    result.raise_for_status()
    if not isinstance(result.content, NationalParkAdventure):
        raise RuntimeError("Expected a structured trip plan.")
    print(result.content.model_dump_json(indent=2))
