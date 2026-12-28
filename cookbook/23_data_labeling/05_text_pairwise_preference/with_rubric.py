"""Compare two answers using an ordered rubric."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field


class Preference(BaseModel):
    winner: Literal["A", "B", "tie"] = Field(..., description="Winner per rubric")


instructions = """\
Compare accuracy first, then completeness, clarity and brevity in that order.
Use the first difference to choose A or B. Return tie if the answers are equally good on all four.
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
    prompt = "How do I cancel my subscription?"
    a = (
        "Go to Settings > Subscription and click 'Cancel'. The cancellation "
        "takes effect at the end of your current billing period."
    )
    b = (
        "You can cancel anytime. Just dig around in the app, you'll find it. "
        "Maybe try the help docs."
    )
    run = agent.run(build_input(prompt, a, b))
    run.raise_for_status()
    if not isinstance(run.content, Preference):
        raise ValueError("Expected a Preference result.")
    print("A", a)
    print("B", b)
    print(run.content.model_dump_json(indent=2))
