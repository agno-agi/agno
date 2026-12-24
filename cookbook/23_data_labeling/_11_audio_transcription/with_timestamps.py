"""
Audio Transcription - With Timestamps
=====================================

Speech-to-text with start/end timing per segment, in seconds from the
start of the clip. Useful for video captioning, jump-to-quote UI, or
chunked playback.
"""

from typing import List

import requests
from agno.agent import Agent, RunOutput
from agno.media import Audio
from pydantic import BaseModel, Field
from rich.pretty import pprint


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
class Segment(BaseModel):
    start_seconds: float = Field(..., ge=0.0, description="Start time in seconds")
    end_seconds: float = Field(..., ge=0.0, description="End time in seconds")
    text: str = Field(..., description="Transcript of this segment")


class TimedTranscript(BaseModel):
    segments: List[Segment]


# ---------------------------------------------------------------------------
# Agent Instructions
# ---------------------------------------------------------------------------
instructions = """\
Transcribe the audio and split it into segments of roughly one sentence
each. For each segment, return the start and end time in seconds from the
beginning of the clip. Times should be monotonically non-decreasing.
"""


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model="google:gemini-3.5-flash",
    instructions=instructions,
    output_schema=TimedTranscript,
)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    url = "https://agno-public.s3.us-east-1.amazonaws.com/demo_data/QA-01.mp3"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    audio_bytes = response.content
    run: RunOutput = agent.run(
        "Transcribe with timestamps.",
        audio=[Audio(content=audio_bytes)],
    )
    run.raise_for_status()
    pprint(run.content)
