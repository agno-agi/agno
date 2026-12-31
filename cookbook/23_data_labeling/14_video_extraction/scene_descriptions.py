"""One structured description per detected scene. Each scene has a name, a
detailed description, and a list of visible objects - the shape used for
video indexing and search.
"""

from typing import List

import httpx
from agno.agent import Agent
from agno.media import Video
from pydantic import BaseModel, Field


class Scene(BaseModel):
    name: str = Field(..., description="Short phrase naming the scene")
    description: str = Field(..., description="One to two sentences of detail")
    visible_objects: List[str] = Field(
        default_factory=list, description="Up to five notable objects in the scene"
    )


class ScenesDocument(BaseModel):
    scenes: List[Scene]


instructions = """\
Watch the clip and split it into distinct scenes. For each scene, return a
short name, a detailed description of what is visually shown, and the
notable objects. A new scene begins when the location, subject, or shot
changes substantially. Do not invent details.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=ScenesDocument,
    )
    url = "https://agno-public.s3.amazonaws.com/demo/sample_seaview.mp4"
    response = httpx.get(url, timeout=30, follow_redirects=True)
    response.raise_for_status()
    video_bytes = response.content
    run = agent.run(
        "Describe each scene in this clip.",
        videos=[Video(content=video_bytes, format="mp4")],
    )
    run.raise_for_status()
    if not isinstance(run.content, ScenesDocument):
        raise ValueError("Expected a ScenesDocument result.")
    print(run.content.model_dump_json(indent=2))
