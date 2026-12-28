"""Speech-to-text with start/end timing per segment, in seconds from the
start of the clip. Useful for video captioning, jump-to-quote UI, or
chunked playback.
"""

from typing import List

import requests
from agno.agent import Agent
from agno.media import Audio
from pydantic import BaseModel, Field


class Segment(BaseModel):
    start_seconds: float = Field(..., ge=0.0, description="Start time in seconds")
    end_seconds: float = Field(..., ge=0.0, description="End time in seconds")
    text: str = Field(..., description="Transcript of this segment")


class TimedTranscript(BaseModel):
    segments: List[Segment]


instructions = """\
Transcribe the audio and split it into segments of roughly one sentence
each. For each segment, return the start and end time in seconds from the
beginning of the clip. Times should be monotonically non-decreasing.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=TimedTranscript,
    )
    url = "https://agno-public.s3.us-east-1.amazonaws.com/demo_data/QA-01.mp3"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    audio_bytes = response.content
    run = agent.run(
        "Transcribe with timestamps.",
        audio=[Audio(content=audio_bytes, format="mp3", mime_type="audio/mpeg")],
    )
    run.raise_for_status()
    if not isinstance(run.content, TimedTranscript):
        raise ValueError("Expected a TimedTranscript result.")
    print(run.content.model_dump_json(indent=2))
