"""
Audio Extraction - Basic
========================

Extract typed structured data from an audio clip. The schema here is a
generic call summary; swap in domain-specific shapes for production use.
"""

from typing import List, Optional

import requests
from agno.agent import Agent, RunOutput
from agno.media import Audio
from pydantic import BaseModel, Field
from rich.pretty import pprint


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
class CallSummary(BaseModel):
    caller_intent: str = Field(..., description="What the caller is trying to do")
    key_topics: List[str] = Field(
        default_factory=list, description="Main topics discussed"
    )
    next_action: Optional[str] = Field(
        None, description="What should happen next, if mentioned"
    )


# ---------------------------------------------------------------------------
# Agent Instructions
# ---------------------------------------------------------------------------
instructions = """\
Listen to the call and extract a structured summary. Use what is actually
said - do not invent topics or actions. If the caller's intent is unclear,
write what you can determine and leave others null.
"""


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model="google:gemini-3.5-flash",
    instructions=instructions,
    output_schema=CallSummary,
)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    url = "https://agno-public.s3.amazonaws.com/demo_data/sample_conversation.wav"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    audio_bytes = response.content
    run: RunOutput = agent.run(
        "Summarize this call.",
        audio=[Audio(content=audio_bytes)],
    )
    run.raise_for_status()
    pprint(run.content)
