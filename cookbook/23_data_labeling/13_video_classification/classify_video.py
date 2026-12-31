"""Assign a single label from a closed set to a video clip. The model watches
the clip end-to-end and emits one label for the whole thing.
"""

from typing import Literal

import httpx
from agno.agent import Agent
from agno.media import Video
from pydantic import BaseModel, Field


class Classification(BaseModel):
    scene_type: Literal[
        "nature",
        "urban",
        "indoor",
        "people",
        "vehicle",
        "animal",
        "other",
    ] = Field(..., description="Dominant scene type in the clip")


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions="""\
Classify short video clips by dominant scene type.
""",
        output_schema=Classification,
    )
    url = "https://agno-public.s3.amazonaws.com/demo/sample_seaview.mp4"
    response = httpx.get(url, timeout=30, follow_redirects=True)
    response.raise_for_status()
    video_bytes = response.content
    run = agent.run(
        "Classify this clip.",
        videos=[Video(content=video_bytes, format="mp4")],
    )
    run.raise_for_status()
    if not isinstance(run.content, Classification):
        raise ValueError("Expected a Classification result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
