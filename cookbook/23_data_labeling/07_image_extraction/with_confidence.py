"""Adds per-field confidence to image attribute extraction. Useful when the
input quality varies (low-res, motion blur, partial occlusion) and you
need to flag uncertain fields for review.
"""

from typing import List, Literal, Optional

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel, Field

Confidence = Literal["high", "medium", "low"]


class ConfidentStr(BaseModel):
    value: Optional[str] = None
    confidence: Confidence


class ConfidentList(BaseModel):
    values: List[str] = Field(default_factory=list)
    confidence: Confidence


class Scene(BaseModel):
    subject: ConfidentStr
    setting: ConfidentStr
    time_of_day: ConfidentStr
    dominant_colors: ConfidentList
    notable_objects: ConfidentList


instructions = """\
Describe the image as a structured Scene. For each field, report
confidence:
- high   - clearly determinable from the image
- medium - inferred but well-supported
- low    - guessed or partially obscured

Be conservative. If you cannot see a field, mark its value null and
confidence low.
"""


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions=instructions,
        output_schema=Scene,
    )
    url = "https://www.gstatic.com/webp/gallery/1.jpg"
    run = agent.run("Extract the scene attributes.", images=[Image(url=url)])
    run.raise_for_status()
    if not isinstance(run.content, Scene):
        raise ValueError("Expected a Scene result.")
    print(url)
    print(run.content.model_dump_json(indent=2))
