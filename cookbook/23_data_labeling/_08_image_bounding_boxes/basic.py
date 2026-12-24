"""Return the main subject and its location within a picture."""

from agno.agent import Agent
from agno.media import Image
from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    label: str
    x: float = Field(ge=0, le=1, description="Left edge as a fraction of image width")
    y: float = Field(ge=0, le=1, description="Top edge as a fraction of image height")
    width: float = Field(gt=0, le=1, description="Fraction of image width")
    height: float = Field(gt=0, le=1, description="Fraction of image height")


if __name__ == "__main__":
    agent = Agent(
        model="google:gemini-3.5-flash",
        instructions="""\
Fit a box tightly around the main subject. Measure from the top left.
Use values from 0 to 1 relative to the full image dimensions.
""",
        output_schema=BoundingBox,
    )
    image = Image(url="https://www.gstatic.com/webp/gallery/2.jpg")
    result = agent.run("Locate the main subject.", images=[image])
    result.raise_for_status()
    box = result.content
    if not isinstance(box, BoundingBox):
        raise ValueError("Expected a bounding box.")
    if box.x + box.width > 1 or box.y + box.height > 1:
        raise ValueError("The box extends beyond the image.")
    print(box.model_dump_json(indent=2))
