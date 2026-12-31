"""Speech-to-text with speaker labels. Each segment is attributed to a
speaker identifier (Speaker A, Speaker B, ...). The model assigns labels
consistently across the clip but does not know real names.
"""

from typing import List

import requests
from agno.agent import Agent
from agno.media import Audio
from pydantic import BaseModel, Field


class DiarizedTurn(BaseModel):
    speaker: str = Field(
        ..., description="Speaker identifier - 'Speaker A', 'Speaker B', etc."
    )
    text: str = Field(..., description="What this speaker said in this turn")


class DiarizedTranscript(BaseModel):
    turns: List[DiarizedTurn]


instructions = """\
Transcribe the audio and split it into turns. Each turn is one continuous
stretch of speech by a single speaker. Label speakers consistently across
the whole clip: the first speaker is "Speaker A", the second is
"Speaker B", and so on. Do not invent names.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=DiarizedTranscript,
    )
    url = "https://agno-public.s3.amazonaws.com/demo_data/sample_conversation.wav"
    response = requests.get(url, timeout=30)
    response.raise_for_status()
    audio_bytes = response.content
    run = agent.run(
        "Transcribe with speaker labels.",
        audio=[Audio(content=audio_bytes, format="wav", mime_type="audio/wav")],
    )
    run.raise_for_status()
    if not isinstance(run.content, DiarizedTranscript):
        raise ValueError("Expected a DiarizedTranscript result.")
    print(run.content.model_dump_json(indent=2))
