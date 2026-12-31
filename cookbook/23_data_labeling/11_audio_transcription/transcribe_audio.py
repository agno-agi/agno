"""Transcribe a short spoken sample with Gemini."""

import httpx
from agno.agent import Agent
from agno.media import Audio
from pydantic import BaseModel, Field


class Transcript(BaseModel):
    text: str = Field(min_length=1, description="Words spoken in the recording")


if __name__ == "__main__":
    url = "https://agno-public.s3.us-east-1.amazonaws.com/demo_data/QA-01.mp3"
    sample = httpx.get(url, timeout=30)
    sample.raise_for_status()
    audio = Audio(content=sample.content, format="mp3", mime_type="audio/mpeg")
    agent = Agent(model="google:gemini-3.5-flash", output_schema=Transcript)
    result = agent.run(
        "Transcribe the speech without adding commentary.", audio=[audio]
    )
    result.raise_for_status()
    if not isinstance(result.content, Transcript):
        raise ValueError("Expected a transcript.")
    print(result.content.text)
