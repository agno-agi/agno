"""Compare JSON object and JSON Schema requests to Inception Mercury 2."""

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
    from agno.models.inception import Inception

    json_agent = Agent(
        model=Inception(id="mercury-2"),
        output_schema=MovieScript,
        use_json_mode=True,
    )
    # Enable native schema requests only on routes that support them.
    schema_agent = Agent(
        model=Inception(id="mercury-2", supports_native_structured_outputs=True),
        output_schema=MovieScript,
    )

    for label, agent in [("JSON object", json_agent), ("JSON Schema", schema_agent)]:
        print(label)
        response = agent.run("Set a mystery in New York. Return a JSON object.")
        response.raise_for_status()
        if not isinstance(response.content, MovieScript):
            raise ValueError("The response did not match MovieScript.")
        print(response.content.model_dump_json(indent=2))
