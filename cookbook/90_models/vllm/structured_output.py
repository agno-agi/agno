"""Turn a story idea into a typed movie script with vLLM."""

from agno.agent import Agent
from agno.models.vllm import VLLM
from pydantic import BaseModel, Field


class MovieScript(BaseModel):
    name: str
    setting: str
    genre: str
    characters: list[str]
    storyline: str = Field(description="Describe the plot in three sentences.")
    ending: str


agent = Agent(
    model=VLLM(id="Qwen/Qwen2.5-7B-Instruct", top_k=20, enable_thinking=False),
    instructions="Write a movie script based on the user's story idea.",
    output_schema=MovieScript,
)

if __name__ == "__main__":
    response = agent.run("Llamas ruling the world")
    if isinstance(response.content, MovieScript):
        print(response.content.model_dump_json(indent=2))
    else:
        raise RuntimeError(f"Expected a movie script, got {response.content}")
