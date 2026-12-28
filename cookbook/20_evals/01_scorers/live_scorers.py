"""Run a real agent and judges with synthetic data. Requires a paid OpenAI API key."""

import asyncio
from copy import deepcopy

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.scorer import (
    CitationScorer,
    GroundednessScorer,
    JudgeScorer,
    OutputScorer,
    ToolCallScorer,
)
from agno.tools import ToolResult, tool
from pydantic import BaseModel

REFERENCE = "Refunds take 30 days."
SITE = "https://manual.example.org"


class RefundPolicy(BaseModel):
    days: int


@tool(output_schema=RefundPolicy)
def get_refund_policy() -> ToolResult:
    """Look up the published refund policy."""
    return ToolResult(content=REFERENCE, structured_content={"days": 30})


async def main() -> None:
    model = OpenAIResponses(
        id="gpt-6.1-terra", store=False, reasoning={"effort": "low"}
    )
    agent = Agent(
        model=model,
        tools=[get_refund_policy],
        instructions=f"""\
Call get_refund_policy exactly once. Repeat its answer verbatim.
Add this citation after the answer [1]({SITE}/returns)

Sources: [Returns]({SITE}/returns)
""",
        telemetry=False,
    )
    run = await agent.arun("How long do refunds take?")
    run.raise_for_status()
    print(run.content)

    tools = ToolCallScorer(
        expected_tools=["get_refund_policy"], validate_results=["get_refund_policy"]
    )
    output = OutputScorer(required=["30 days"], max_tool_calls=1)
    citations = CitationScorer(SITE)
    grounding = GroundednessScorer(model, reference=REFERENCE)
    judge = JudgeScorer(
        model,
        criteria="Does the answer clearly state the 30-day refund period?",
        mode="numeric",
        threshold=8,
    )
    for scorer in (tools, output, citations, grounding, judge):
        score = await scorer.ascore(run)
        print(type(scorer).__name__, score.passed, score.value, score.reason)

    # Keep the link identical and change only the claim.
    if not isinstance(run.content, str) or "30 days" not in run.content:
        print("The answer omitted the 30-day claim. Skipping the comparison.")
        return

    wrong = deepcopy(run)
    wrong.content = run.content.replace("30 days", "60 days")
    print("Citation format after editing", (await citations.ascore(wrong)).passed)
    verdict = await grounding.ascore(wrong)
    print("60-day claim with the same citation", verdict.passed, verdict.reason)
    print("Evidence source", (verdict.detail or {}).get("evidence_state"))


if __name__ == "__main__":
    asyncio.run(main())
