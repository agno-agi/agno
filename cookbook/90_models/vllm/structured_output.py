"""Turn a story idea into a typed movie script with vLLM."""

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
    from agno.models.vllm import VLLM

    agent = Agent(
        model=VLLM(id="Qwen/Qwen2.5-7B-Instruct", top_k=20, enable_thinking=False),
        instructions="Write a movie script based on the user's story idea.",
        output_schema=MovieScript,
    )

    response = agent.run("Pitch a comedy about llamas ruling the world.")
    response.raise_for_status()
    if not isinstance(response.content, MovieScript):
        raise ValueError("Expected a movie script matching the schema.")
    print(response.content.model_dump_json(indent=2))
