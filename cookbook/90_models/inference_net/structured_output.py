"""
Inference.net Structured Output
===============================

Return a typed Pydantic object from an Inference.net model.
"""

from typing import List

from agno.agent import Agent
from agno.models.inference_net import InferenceNet
from pydantic import BaseModel, Field


class ReleaseSummary(BaseModel):
    title: str = Field(..., description="Short title for the release.")
    highlights: List[str] = Field(..., description="Key changes in the release.")
    breaking_changes: bool = Field(
        ..., description="Whether the release contains breaking changes."
    )


agent = Agent(
    model=InferenceNet(id="deepseek-v4.1-flash-1017"),
    description="Extract a structured release summary from the provided notes.",
    output_schema=ReleaseSummary,
)

if __name__ == "__main__":
    agent.print_response(
        "v2.1 adds streaming tool calls and reduces p95 latency by 30% with full backwards compatibility."
    )
