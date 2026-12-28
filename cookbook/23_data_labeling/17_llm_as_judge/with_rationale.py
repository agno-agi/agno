"""Explain a score with a short observation about the answer."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class Score(BaseModel):
    overall: int = Field(..., ge=1, le=5, description="Overall quality 1-5")
    rationale: str = Field(..., description="One sentence explaining the score")


instructions = """\
Rate the answer from 1 to 5, where 5 is excellent.
Explain the rating in one sentence with a specific detail from the answer.
"""


def build_input(prompt: str, response: str) -> str:
    return f"Prompt:\n{prompt}\n\nResponse:\n{response}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Score,
    )
    prompt = "Suggest a name for a side project that helps people sleep better."
    response = "How about 'Drift'? The name suggests drifting off to sleep."
    run = agent.run(build_input(prompt, response))
    run.raise_for_status()
    if not isinstance(run.content, Score):
        raise ValueError("Expected a Score result.")
    print(response)
    print(run.content.model_dump_json(indent=2))
