"""Ask DeepInfra for a movie pitch in JSON and validate it with Pydantic."""

from agno.agent import Agent
from agno.models.deepinfra import DeepInfra
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="A three-sentence plot summary.")
    ending: str


if __name__ == "__main__":
    agent = Agent(
        model=DeepInfra(id="microsoft/phi-4"),
        output_schema=MovieScript,
        use_json_mode=True,
    )
    response = agent.run(
        "Pitch an original mystery set in a New York subway station. Return a JSON object."
    )
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("The response did not match MovieScript.")
    print(response.content.model_dump_json(indent=2))
