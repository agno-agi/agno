"""Score an answer on four criteria and give an overall rating."""

from agno.agent import Agent
from pydantic import BaseModel, Field


class RubricScore(BaseModel):
    correctness: int = Field(..., ge=1, le=5, description="Is everything stated true")
    completeness: int = Field(
        ..., ge=1, le=5, description="Does it answer the prompt fully"
    )
    clarity: int = Field(
        ..., ge=1, le=5, description="Easy to understand for the target reader"
    )
    concision: int = Field(..., ge=1, le=5, description="Free of wasted words")
    overall: int = Field(..., ge=1, le=5, description="Holistic quality")


instructions = """\
Score each criterion from 1 to 5. Use 1 for unusable and 5 for excellent.
Consider whether a serious error should lower the overall score even when the writing is clear.
"""


def build_input(prompt: str, response: str) -> str:
    return f"Prompt:\n{prompt}\n\nResponse:\n{response}"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions=instructions,
        output_schema=RubricScore,
    )
    prompt = "How do I cancel my subscription?"
    response = (
        "Go to Settings > Subscription and click 'Cancel'. The cancellation "
        "takes effect at the end of your current billing period."
    )
    run = agent.run(build_input(prompt, response))
    run.raise_for_status()
    if not isinstance(run.content, RubricScore):
        raise ValueError("Expected a RubricScore result.")
    print(response)
    print(run.content.model_dump_json(indent=2))
