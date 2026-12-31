"""Adds per-box confidence so downstream consumers can threshold or send
low-confidence boxes to a human reviewer.
"""

from typing import Literal

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    label: str = Field(..., description="What the box contains")
    x: float = Field(..., ge=0.0, le=1.0, description="Top-left x in [0, 1]")
    y: float = Field(..., ge=0.0, le=1.0, description="Top-left y in [0, 1]")
    width: float = Field(..., gt=0.0, le=1.0, description="Width in [0, 1]")
    height: float = Field(..., gt=0.0, le=1.0, description="Height in [0, 1]")
    confidence: Literal["high", "medium", "low"] = Field(
        ..., description="Confidence in the box and label"
    )


instructions = """\
Locate the main subject of the image and return a bounding box plus a
confidence. Coordinates are relative to the full image:
- x, y: top-left corner, each in [0, 1]
- width, height: size, each in [0, 1]

The box should be tight: include the subject and exclude as much background
as possible without clipping the subject.

Confidence reflects both the box and the label:
- high   - subject is clearly visible, box is tight and accurate
- medium - subject is identifiable but partly occluded, box is approximate
- low    - subject is barely visible or you are guessing at the location
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=BoundingBox,
    )
    url = "https://www.gstatic.com/webp/gallery/2.jpg"
    run = agent.run(
        "Locate the main subject and report confidence.", images=[Image(url=url)]
    )
    run.raise_for_status()
    if not isinstance(run.content, BoundingBox):
        raise ValueError("Expected a BoundingBox result.")
    box = run.content
    if box.x + box.width > 1 or box.y + box.height > 1:
        raise ValueError("The box extends beyond the image.")
    print(url)
    print(run.content.model_dump_json(indent=2))
