"""
SpicyAPI Structured Output
==========================

Return a validated Pydantic model from SpicyAPI.
"""

from typing import List

from agno.agent import Agent
from agno.models.spicyapi import SpicyAPI
from pydantic import BaseModel, Field


class ReleaseNote(BaseModel):
    title: str = Field(..., description="Short headline for the release.")
    highlights: List[str] = Field(..., description="Two or three key changes.")


agent = Agent(
    model=SpicyAPI(id="deepseek/v4.1-flash/chat"),
    output_schema=ReleaseNote,
)

if __name__ == "__main__":
    agent.print_response("Draft a short release note for adding streaming support.")
