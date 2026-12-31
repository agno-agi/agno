"""Choose the stronger of two answers to the same question."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Preference(BaseModel):
    winner: Literal["A", "B", "tie"] = Field(
        ..., description="Which response is better, or 'tie' if equally good"
    )


instructions = """\
Choose the response that better answers the prompt.
Return A, B or tie. Reserve tie for responses of equal quality.
"""


def build_input(prompt: str, response_a: str, response_b: str) -> str:
    return (
        f"Prompt:\n{prompt}\n\nResponse A:\n{response_a}\n\nResponse B:\n{response_b}"
    )


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=Preference,
    )
    prompt = "Explain why the sky is blue, in one sentence."
    a = (
        "Sunlight scatters off air molecules, and shorter (blue) wavelengths "
        "scatter more than longer ones, so we see blue from every direction."
    )
    b = "Because of physics."
    run = agent.run(build_input(prompt, a, b))
    run.raise_for_status()
    if not isinstance(run.content, Preference):
        raise ValueError("Expected a Preference result.")
    print("A", a)
    print("B", b)
    print(run.content.model_dump_json(indent=2))
