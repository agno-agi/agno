"""Score two answers to the same question on a five-point scale."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class Score(BaseModel):
    overall: int = Field(
        ...,
        ge=1,
        le=5,
        description="Overall quality on a 1-5 scale where 5 is excellent",
    )


instructions = """\
Rate the response from 1 to 5. Use 1 for unusable, 2 for poor, 3 for acceptable,
4 for good and 5 for excellent.
"""


def build_input(prompt: str, response: str) -> str:
    return f"Prompt:\n{prompt}\n\nResponse:\n{response}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Score,
    )
    prompt = "Explain why the sky is blue, in one sentence."
    samples = [
        (
            "Sunlight scatters off air molecules and shorter (blue) wavelengths "
            "scatter more, so blue dominates what we see."
        ),
        "It just is.",
    ]
    for response in samples:
        run = agent.run(build_input(prompt, response))
        run.raise_for_status()
        if not isinstance(run.content, Score):
            raise ValueError("Expected a Score result.")
        print(response)
        print(run.content.model_dump_json(indent=2))
