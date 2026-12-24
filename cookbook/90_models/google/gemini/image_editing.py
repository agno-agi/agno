"""Recolor a workflow diagram with Gemini and save the edited image."""

from mimetypes import guess_extension
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.media import Image
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    diagram = cookbook / "04_workflows/assets/parallel_steps.png"

    agent = Agent(
        model=Gemini(id="gemini-3.7-flash", response_modalities=["Text", "Image"])
    )
    response = agent.run(
        "Highlight parallel branches with different colors. Preserve all text, connections and layout.",
        images=[Image(filepath=diagram)],
    )
    if not response.images or not response.images[0].content:
        raise RuntimeError(response.content or "The model returned no image.")

    suffix = guess_extension(response.images[0].mime_type or "image/png") or ".bin"
    with NamedTemporaryFile(prefix="agno-", suffix=suffix, delete=False) as output:
        output.write(response.images[0].content)
    print("Saved to", output.name)
