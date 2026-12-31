"""Explain which answer better fits the prompt."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Preference(BaseModel):
    winner: Literal["A", "B", "tie"] = Field(
        ..., description="Which response is better"
    )
    rationale: str = Field(..., description="One sentence explaining the decision")


instructions = """\
Choose the better answer and give a one-sentence explanation.
Name the quality that made the difference, such as clarity or accuracy.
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
    prompt = "Suggest a name for a side project that helps people sleep better."
    a = "How about 'Drift'? The name suggests drifting off to sleep."
    b = "SleepHelperProMaxXL"
    run = agent.run(build_input(prompt, a, b))
    run.raise_for_status()
    if not isinstance(run.content, Preference):
        raise ValueError("Expected a Preference result.")
    print("A", a)
    print("B", b)
    print(run.content.model_dump_json(indent=2))
