"""Compare movie script output modes with Cerebras in two requests."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


if __name__ == "__main__":
    from agno.models.cerebras import Cerebras

    structured_output_agent = Agent(
        model=Cerebras(id="gpt-oss-120b"),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    guided_output_agent = Agent(
        model=Cerebras(id="gpt-oss-120b", strict_output=False),
        output_schema=MovieScript,
        instructions="Write a movie script based on the requested setting or story idea.",
    )

    for label, agent in [
        ("Strict schema", structured_output_agent),
        ("Guided schema", guided_output_agent),
    ]:
        print(label)
        response = agent.run("Set a mystery in New York.")
        response.raise_for_status()
        if not isinstance(response.content, MovieScript):
            raise ValueError("Expected a movie script matching the schema.")
        print(response.content.model_dump_json(indent=2))
