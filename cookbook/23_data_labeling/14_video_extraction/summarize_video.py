"""Extract a clip-level summary plus a flat list of scenes. The shape most
useful for "give me an overview" tasks - chapters, thumbnails, index
metadata.
"""

from typing import List, Optional

import httpx
from agno.agent import Agent
from agno.media import Video
from pydantic import BaseModel, Field


class VideoSummary(BaseModel):
    overall_summary: str = Field(
        ..., description="Two-sentence summary of the whole clip"
    )
    dominant_subject: Optional[str] = Field(
        None, description="Main subject of the clip"
    )
    scenes: List[str] = Field(
        default_factory=list,
        description="Distinct scenes in order, each as a short phrase",
    )


instructions = """\
Watch the clip and summarize it. List distinct scenes in chronological
order as short phrases (e.g. "wide shot of harbor", "close-up of seagulls").
Skip transitions and filler. The summary should reflect what is actually
shown, not what the clip is "about" thematically.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=VideoSummary,
    )
    url = "https://agno-public.s3.amazonaws.com/demo/sample_seaview.mp4"
    response = httpx.get(url, timeout=30, follow_redirects=True)
    response.raise_for_status()
    video_bytes = response.content
    run = agent.run(
        "Summarize this clip and list the scenes.",
        videos=[Video(content=video_bytes, format="mp4")],
    )
    run.raise_for_status()
    if not isinstance(run.content, VideoSummary):
        raise ValueError("Expected a VideoSummary result.")
    print(run.content.model_dump_json(indent=2))
