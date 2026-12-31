"""Turn the supplier review into a structured proposal for a human reviewer."""

from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field
from review import QUESTION, build_review


class Decision(BaseModel):
    recommendation: Literal["extend pilot", "request evidence", "stop pilot"]
    conviction: Literal["low", "medium", "high"]
    allocation_usd: int = Field(ge=0, le=5000)
    rationale: str
    risk: str
    citations: list[Literal["Market", "Margins", "Delivery"]] = Field(min_length=1)


if __name__ == "__main__":
    memo = build_review().run(QUESTION)
    memo.raise_for_status()
    if not memo.content:
        raise RuntimeError(f"Review failed: {memo.content}")

    chair = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=Decision,
        instructions="""\
Recommend a next step for a human reviewer. Use only the supplied evidence.
Propose a pilot budget up to $5,000 for an extension. Use zero otherwise.
Cite the sections supporting the recommendation and identify the biggest uncertainty.
""",
    )
    result = chair.run(str(memo.content))
    result.raise_for_status()
    if not isinstance(result.content, Decision):
        raise RuntimeError(f"No structured decision: {result.content}")
    if (result.content.recommendation == "extend pilot") != (
        result.content.allocation_usd > 0
    ):
        raise ValueError("Only a pilot extension should have a positive budget.")
    print("Review memo")
    print(memo.content)
    print("Pending human review")
    print(result.content.model_dump_json(indent=2))
