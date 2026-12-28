"""Detect multiple objects of multiple classes in one image. The output is a
list of boxes, each with a label and normalized coordinates.
"""

from typing import List

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    label: str = Field(..., description="Object class for this box")
    x: float = Field(..., ge=0.0, le=1.0)
    y: float = Field(..., ge=0.0, le=1.0)
    width: float = Field(..., gt=0.0, le=1.0)
    height: float = Field(..., gt=0.0, le=1.0)


class Detection(BaseModel):
    boxes: List[BoundingBox] = Field(
        default_factory=list, description="All detected objects in the image"
    )


instructions = """\
Detect every distinct object in the image. For each one, return a label
and a tight bounding box in normalized coordinates (top-left x and y,
width, height - all in [0, 1]).

Skip background elements (sky, road surface) unless they are the subject.
Skip duplicates: if two objects are nearly identical and overlapping,
report a single box.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=Detection,
    )
    url = "https://storage.googleapis.com/generativeai-downloads/images/generated_elephants_giraffes_zebras_sunset.jpg"
    run = agent.run("Detect every object in this image.", images=[Image(url=url)])
    run.raise_for_status()
    if not isinstance(run.content, Detection):
        raise ValueError("Expected a Detection result.")
    for box in run.content.boxes:
        if box.x + box.width > 1 or box.y + box.height > 1:
            raise ValueError(f"The box for {box.label} extends beyond the image.")
    print(url)
    print(run.content.model_dump_json(indent=2))
